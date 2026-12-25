"""Admin RBAC user management, 2FA policy assignment, audit logs, and reserved Guangzhou ERP user pull endpoint."""
import json
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from .audit_service import compute_diff, format_diff_summary
from .auth import hash_password, require_perm, require_sync_token
from .auth_security import ALL_PERMS, ROLE_PERMS, effective_perms, log_audit, must_use_2fa
from .db import pool
from .rbac_catalog import get_role_perms
from .routes_users import USER_RE, req_ip

router = APIRouter(prefix="/api/v1", tags=["user-admin"])


class UserCreateReq(BaseModel):
    username: str
    password: str
    display_name: str = ""
    email: str = ""
    role: str = "sales"
    require_2fa: bool = False
    permissions: dict[str, bool] = {}


class UserPatchReq(BaseModel):
    display_name: str | None = None
    email: str | None = None
    role: str | None = None
    status: str | None = None
    require_2fa: bool | None = None
    permissions: dict[str, bool | None] | None = None
    force_logout: bool = False


class ErpUserItem(BaseModel):
    gz_user_id: int
    username: str
    display_name: str = ""
    email: str = ""
    dept: str = ""
    role_hint: str = "sales"
    active: bool = True


class ErpUserSyncReq(BaseModel):
    users: list[ErpUserItem]


@router.get("/users")
def list_users(admin: dict = Depends(require_perm("can_manage_users"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, username, display_name, email, role, status, permissions_json,
                          require_2fa, totp_verified, source, gz_user_id, gz_dept, last_login_at, created_at
                   FROM users ORDER BY id ASC"""
            )
            rows = cur.fetchall()
    for r in rows:
        r["role_perms"] = get_role_perms(r["role"] or "viewer")
        r["effective_perms"] = effective_perms(r)
        r["must_use_2fa"] = must_use_2fa(r)
    return rows


@router.post("/users")
def create_user(req: UserCreateReq, request: Request, admin: dict = Depends(require_perm("can_manage_users"))):
    uname = req.username.strip()
    if not USER_RE.fullmatch(uname):
        raise HTTPException(status_code=400, detail="账号名需 3–32 位字母、数字、点或下划线")
    if req.role not in ROLE_PERMS:
        raise HTTPException(status_code=400, detail="无效角色")
    if len(req.password) < 8:
        raise HTTPException(status_code=400, detail="初始密码至少 8 位")
    perms = {k: bool(v) for k, v in req.permissions.items() if k in ALL_PERMS}
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE lower(username) = lower(%s)", (uname,))
            if cur.fetchone():
                raise HTTPException(status_code=409, detail="账号已存在")
            cur.execute(
                """INSERT INTO users (username, display_name, email, password_hash, role, status, require_2fa, permissions_json, source)
                   VALUES (%s,%s,%s,%s,%s,'active',%s,%s::jsonb,'local') RETURNING id""",
                (uname, req.display_name.strip() or uname, req.email.strip().lower(), hash_password(req.password), req.role, req.require_2fa, json.dumps(perms)),
            )
            uid = int(cur.fetchone()["id"])
        conn.commit()
    request.state.audit_logged = True
    after_snap = {"username": uname, "display_name": req.display_name.strip() or uname, "email": req.email.strip().lower(), "role": req.role, "require_2fa": req.require_2fa, "permissions": perms}
    log_audit(
        admin["sub"], "user_create", uname, req_ip(request), True, f"角色={req.role} 强制2FA={'是' if req.require_2fa else '否'}",
        user_id=admin["uid"], actor_name=admin.get("display_name"), category="create", module="system",
        method="POST", path=request.url.path, resource_type="user", resource_id=str(uid),
        after_json=after_snap, user_agent=request.headers.get("user-agent", ""),
    )
    return {"ok": True, "id": uid}


@router.patch("/users/{uid}")
def patch_user(uid: int, req: UserPatchReq, request: Request, admin: dict = Depends(require_perm("can_manage_users"))):
    if req.role is not None and req.role not in ROLE_PERMS:
        raise HTTPException(status_code=400, detail="无效角色")
    if req.status is not None and req.status not in ("active", "disabled", "pending_approval"):
        raise HTTPException(status_code=400, detail="无效状态")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE id = %s", (uid,))
            target = cur.fetchone()
            if not target:
                raise HTTPException(status_code=404, detail="账号不存在")
            if target["id"] == admin["uid"] and ((req.role and req.role != target["role"]) or (req.status and req.status != "active")):
                raise HTTPException(status_code=400, detail="不能修改自己的角色或停用自己")
            if target["role"] == "super_admin" and req.role and req.role != "super_admin":
                raise HTTPException(status_code=400, detail="不可更改系统超级管理员的角色")
            if target["role"] == "super_admin" and req.status and req.status != "active":
                raise HTTPException(status_code=400, detail="不可停用系统超级管理员")
            if target["role"] == "super_admin" and req.permissions is not None:
                raise HTTPException(status_code=400, detail="超级管理员固定拥有全部权限")
            if target["id"] == admin["uid"] and req.permissions is not None and req.permissions.get("can_manage_users") is False:
                raise HTTPException(status_code=400, detail="不能取消自己的账号与权限管理权限")
            next_role = req.role or target["role"] or "viewer"
            role_base = get_role_perms(next_role)
            perm_note = ""
            if req.permissions is not None:
                cleaned: dict[str, bool] = {}
                for k, v in req.permissions.items():
                    if k in ALL_PERMS and isinstance(v, bool) and v != role_base.get(k):
                        cleaned[k] = v
                perms = cleaned
                if not cleaned:
                    perm_note = " perms=reset"
                else:
                    plus = sum(1 for v in cleaned.values() if v)
                    minus = sum(1 for v in cleaned.values() if not v)
                    perm_note = f" perms=override(+{plus}/-{minus})"
            else:
                perms = target["permissions_json"]
            bump = 1 if (req.force_logout or (req.status and req.status != "active") or (req.require_2fa is True and not target["totp_verified"])) else 0
            cur.execute(
                """UPDATE users SET
                       display_name = COALESCE(%s, display_name),
                       email = COALESCE(%s, email),
                       role = COALESCE(%s, role),
                       status = COALESCE(%s, status),
                       require_2fa = COALESCE(%s, require_2fa),
                       permissions_json = %s::jsonb,
                       token_version = token_version + %s
                   WHERE id = %s RETURNING id, username, role, status, require_2fa, permissions_json""",
                (req.display_name, req.email, req.role, req.status, req.require_2fa, json.dumps(perms or {}), bump, uid),
            )
            updated = cur.fetchone()
        conn.commit()
    before_snap = {k: target.get(k) for k in ("display_name", "email", "role", "status", "require_2fa", "permissions_json")}
    after_snap = {
        "display_name": req.display_name if req.display_name is not None else target.get("display_name"),
        "email": req.email if req.email is not None else target.get("email"),
        "role": updated["role"], "status": updated["status"], "require_2fa": updated["require_2fa"],
        "permissions_json": updated["permissions_json"] or {},
    }
    diffs = compute_diff(before_snap, after_snap)
    detail = format_diff_summary(diffs) if diffs else (f"强制下线" if req.force_logout else f"role={updated['role']} st={updated['status']} 2fa={updated['require_2fa']}{perm_note}")
    request.state.audit_logged = True
    log_audit(
        admin["sub"], "user_patch", target["username"], req_ip(request), True, detail,
        user_id=admin["uid"], actor_name=admin.get("display_name"), category="update", module="system",
        method="PATCH", path=request.url.path, resource_type="user", resource_id=str(uid),
        before_json=before_snap, after_json=after_snap, diff_json=diffs or None,
        user_agent=request.headers.get("user-agent", ""),
    )
    return updated


@router.post("/users/{uid}/reset-2fa")
def reset_user_2fa(uid: int, request: Request, admin: dict = Depends(require_perm("can_manage_users"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE users SET totp_secret_enc = '', totp_verified = FALSE, last_totp_step = 0,
                       totp_recovery_hashes = '[]'::jsonb, token_version = token_version + 1
                   WHERE id = %s RETURNING username""",
                (uid,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="账号不存在")
        conn.commit()
    request.state.audit_logged = True
    log_audit(
        admin["sub"], "user_reset_2fa", row["username"], req_ip(request), True, "管理员重置 2FA 并强制下线",
        user_id=admin["uid"], actor_name=admin.get("display_name"), category="update", module="system",
        method="POST", path=request.url.path, resource_type="user", resource_id=str(uid),
        user_agent=request.headers.get("user-agent", ""),
    )
    return {"ok": True}


@router.get("/auth/audit-logs")
def audit_logs(admin: dict = Depends(require_perm("can_manage_users"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM auth_audit_logs ORDER BY id DESC LIMIT 80")
            return cur.fetchall()


@router.post("/erp/users/sync")
def sync_erp_users(req: ErpUserSyncReq, _tok: str = Depends(require_sync_token)):
    """Reserved interface for pulling Guangzhou ERP accounts (protected by X-ERP-Sync-Token + IP allowlist)."""
    created = updated = 0
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for item in req.users:
                role = item.role_hint if item.role_hint in ROLE_PERMS and item.role_hint != "super_admin" else "sales"
                st = "active" if item.active else "disabled"
                cur.execute("SELECT id FROM users WHERE gz_user_id = %s OR username = %s LIMIT 1", (item.gz_user_id, item.username))
                row = cur.fetchone()
                if row:
                    cur.execute(
                        """UPDATE users SET display_name=%s, email=%s, role=%s, status=%s, source='gz_erp',
                               gz_user_id=%s, gz_dept=%s WHERE id=%s""",
                        (item.display_name or item.username, item.email.lower(), role, st, item.gz_user_id, item.dept, row["id"]),
                    )
                    updated += 1
                else:
                    cur.execute(
                        """INSERT INTO users (username, display_name, email, password_hash, role, status, source, gz_user_id, gz_dept, require_2fa)
                           VALUES (%s,%s,%s,%s,%s,%s,'gz_erp',%s,%s,%s)""",
                        (item.username, item.display_name or item.username, item.email.lower(), hash_password("GzSyncTemp!2026"), role, st, item.gz_user_id, item.dept, role in ("admin", "manager")),
                    )
                    created += 1
        conn.commit()
    log_audit("gz_erp_sync", "erp_users_sync", "gz_erp", "erp", True, f"created={created} updated={updated}", category="update", module="system")
    return {"created": created, "updated": updated}


@router.get("/erp/users/status")
def erp_user_sync_status(admin: dict = Depends(require_perm("can_manage_users"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt, MAX(created_at) AS last_at FROM users WHERE source = 'gz_erp'")
            r = cur.fetchone() or {}
    return {"gz_user_count": int(r.get("cnt") or 0), "last_sync_at": r.get("last_at"), "endpoint": "/api/v1/erp/users/sync"}
