"""Account self-service and admin helpers: password change/reset and customizable Agent-grouped RBAC role matrix."""
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from .audit_service import compute_diff, format_diff_summary
from .auth import create_jwt, hash_password, require_perm, require_user, verify_password
from .auth_security import log_audit
from .config import settings
from .db import pool
from .rbac_catalog import ROLE_LABEL, ROLE_ORDER, build_roles_payload, get_role_perms, reset_role_perms, save_role_perms
from .routes_users import req_ip

router = APIRouter(prefix="/api/v1", tags=["account"])


class PasswordReq(BaseModel):
    old_password: str
    new_password: str


class RolePermsUpdateReq(BaseModel):
    perms: dict[str, bool]


def check_password(pw: str) -> None:
    if len(pw) < 10 or not any(c.isalpha() for c in pw) or not any(c.isdigit() for c in pw):
        raise HTTPException(status_code=400, detail="密码至少 10 位且需同时包含字母与数字")


@router.get("/auth/roles")
def roles(user: dict = Depends(require_user)):
    can_edit = bool((user.get("perms") or {}).get("can_manage_users"))
    return build_roles_payload(settings.admin_user, can_edit=can_edit)


@router.put("/auth/roles/{role}")
def update_role_perms(role: str, req: RolePermsUpdateReq, request: Request, admin: dict = Depends(require_perm("can_manage_users"))):
    if role not in ROLE_ORDER or role == "super_admin":
        raise HTTPException(status_code=400, detail="无效角色或不可修改超级管理员权限")
    if role == admin["role"] and req.perms.get("can_manage_users") is False:
        raise HTTPException(status_code=400, detail="不可取消当前角色自身的账号与权限管理权限，防止锁死后台")
    prev = get_role_perms(role)
    updated = save_role_perms(role, req.perms, admin["sub"])
    added = sum(1 for k, v in updated.items() if v and not prev.get(k))
    removed = sum(1 for k, v in updated.items() if not v and prev.get(k))
    diffs = compute_diff(prev, updated)
    request.state.audit_logged = True
    detail = format_diff_summary(diffs) if diffs else f"role={role} +{added}/-{removed}"
    log_audit(
        admin["sub"], "role_perms_update", ROLE_LABEL.get(role, role), req_ip(request), True, detail,
        user_id=admin["uid"], actor_name=admin.get("display_name"), category="update", module="system",
        method="PUT", path=request.url.path, resource_type="role", resource_id=role,
        before_json=prev, after_json=updated, diff_json=diffs or None, user_agent=request.headers.get("user-agent", ""),
    )
    return {"ok": True, "roles": build_roles_payload(settings.admin_user, can_edit=True)}


@router.post("/auth/roles/{role}/reset")
def reset_role_perms_api(role: str, request: Request, admin: dict = Depends(require_perm("can_manage_users"))):
    if role not in ROLE_ORDER or role == "super_admin":
        raise HTTPException(status_code=400, detail="无效角色或不可重置超级管理员权限")
    prev = get_role_perms(role)
    reset_role_perms(role)
    after = get_role_perms(role)
    diffs = compute_diff(prev, after)
    request.state.audit_logged = True
    log_audit(
        admin["sub"], "role_perms_reset", ROLE_LABEL.get(role, role), req_ip(request), True,
        format_diff_summary(diffs) if diffs else f"role={role} 还原为系统默认权限",
        user_id=admin["uid"], actor_name=admin.get("display_name"), category="update", module="system",
        method="POST", path=request.url.path, resource_type="role", resource_id=role,
        before_json=prev, after_json=after, diff_json=diffs or None, user_agent=request.headers.get("user-agent", ""),
    )
    return {"ok": True, "roles": build_roles_payload(settings.admin_user, can_edit=True)}


@router.post("/auth/change-password")
def change_password(req: PasswordReq, request: Request, user: dict = Depends(require_user)):
    if user["sub"] == settings.admin_user:
        raise HTTPException(status_code=400, detail="内置超级管理员的密码由服务器配置管理（每次启动按配置重置），不能在这里修改")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, role, password_hash FROM users WHERE id = %s", (user["uid"],))
            u = cur.fetchone()
            if not verify_password(req.old_password, u["password_hash"]):
                request.state.audit_logged = True
                log_audit(
                    user["sub"], "password_change_fail", user["sub"], req_ip(request), False, "当前密码不正确",
                    user_id=user["uid"], actor_name=user.get("display_name"), category="auth", module="system",
                    method="POST", path=request.url.path, status_code=400, user_agent=request.headers.get("user-agent", ""),
                )
                raise HTTPException(status_code=400, detail="当前密码不正确")
            check_password(req.new_password)
            if req.new_password == req.old_password:
                raise HTTPException(status_code=400, detail="新密码不能与当前密码相同")
            cur.execute("UPDATE users SET password_hash = %s, token_version = token_version + 1 WHERE id = %s RETURNING token_version", (hash_password(req.new_password), u["id"]))
            ver = int(cur.fetchone()["token_version"])
        conn.commit()
    request.state.audit_logged = True
    log_audit(
        user["sub"], "password_change", user["sub"], req_ip(request), True, "本人修改密码，其他设备的登录已失效",
        user_id=user["uid"], actor_name=user.get("display_name"), category="auth", module="system",
        method="POST", path=request.url.path, user_agent=request.headers.get("user-agent", ""),
    )
    return {"ok": True, "token": create_jwt(u["username"], u["role"], uid=int(u["id"]), ver=ver, mfa=bool(user.get("mfa")), purpose="access")}


@router.post("/users/{uid}/reset-password")
def reset_password(uid: int, request: Request, admin: dict = Depends(require_perm("can_manage_users"))):
    temp = secrets.token_urlsafe(10)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT username, role FROM users WHERE id = %s", (uid,))
            u = cur.fetchone()
            if not u:
                raise HTTPException(status_code=404, detail="账号不存在")
            if u["username"] == settings.admin_user or (u["role"] == "super_admin" and admin["role"] != "super_admin"):
                raise HTTPException(status_code=400, detail="超级管理员的密码不能由其他人重置")
            cur.execute("UPDATE users SET password_hash = %s, token_version = token_version + 1 WHERE id = %s", (hash_password(temp), uid))
        conn.commit()
    request.state.audit_logged = True
    log_audit(
        admin["sub"], "user_reset_password", u["username"], req_ip(request), True, "生成一次性临时密码并强制下线",
        user_id=admin["uid"], actor_name=admin.get("display_name"), category="update", module="system",
        method="POST", path=request.url.path, resource_type="user", resource_id=str(uid),
        user_agent=request.headers.get("user-agent", ""),
    )
    return {"ok": True, "temp_password": temp}
