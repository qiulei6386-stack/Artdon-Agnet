"""Account self-service and admin helpers that complement routes_users / routes_user_admin (2FA, RBAC stay there):
own password change, admin password reset with a one-time temporary password, and the role / permission matrix for the UI."""
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from .auth import create_jwt, hash_password, require_perm, require_user, verify_password
from .auth_security import ALL_PERMS, ROLE_PERMS, log_audit
from .config import settings
from .db import pool
from .routes_users import req_ip

router = APIRouter(prefix="/api/v1", tags=["account"])
ROLE_LABEL = {"super_admin": "超级管理员", "admin": "管理员", "manager": "主管", "sales": "外贸业务", "engineer": "工程技术", "viewer": "只读访客"}
PERM_LABEL = {
    "can_manage_users": ("系统", "账号管理：审批注册、改角色、停用、重置密码与 2FA"),
    "can_manage_llm": ("系统", "模型密钥、任务路由与外部系统配置"),
    "can_onboard_crm": ("客户", "确认线索入库（写入 CRM）"),
    "can_approve_quote": ("审批", "审批报价与技术资料、补录物料成本"),
    "can_send_outreach": ("客户", "批准对外发送开发信与回复"),
    "can_run_discovery": ("客户", "运行客户搜索"),
    "can_run_research": ("客户", "运行企业背调"),
    "can_edit_workflows": ("画布", "编辑自己的工作流模板"),
}


class PasswordReq(BaseModel):
    old_password: str
    new_password: str


def check_password(pw: str) -> None:
    if len(pw) < 10 or not any(c.isalpha() for c in pw) or not any(c.isdigit() for c in pw):
        raise HTTPException(status_code=400, detail="密码至少 10 位且需同时包含字母与数字")


@router.get("/auth/roles")
def roles(user: dict = Depends(require_user)):
    return {"roles": [{"key": r, "label": ROLE_LABEL.get(r, r)} for r in ROLE_PERMS],
            "perms": [{"key": p, "group": PERM_LABEL[p][0], "label": PERM_LABEL[p][1], "roles": [r for r, m in ROLE_PERMS.items() if m.get(p)]} for p in ALL_PERMS],
            "env_admin": settings.admin_user}


@router.post("/auth/change-password")
def change_password(req: PasswordReq, request: Request, user: dict = Depends(require_user)):
    if user["sub"] == settings.admin_user:
        raise HTTPException(status_code=400, detail="内置超级管理员的密码由服务器配置管理（每次启动按配置重置），不能在这里修改")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, role, password_hash FROM users WHERE id = %s", (user["uid"],))
            u = cur.fetchone()
            if not verify_password(req.old_password, u["password_hash"]):
                log_audit(user["sub"], "password_change_fail", user["sub"], req_ip(request), False, "当前密码不正确")
                raise HTTPException(status_code=400, detail="当前密码不正确")
            check_password(req.new_password)
            if req.new_password == req.old_password:
                raise HTTPException(status_code=400, detail="新密码不能与当前密码相同")
            cur.execute("UPDATE users SET password_hash = %s, token_version = token_version + 1 WHERE id = %s RETURNING token_version", (hash_password(req.new_password), u["id"]))
            ver = int(cur.fetchone()["token_version"])
        conn.commit()
    log_audit(user["sub"], "password_change", user["sub"], req_ip(request), True, "本人修改密码，其他设备的登录已失效")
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
    log_audit(admin["sub"], "user_reset_password", u["username"], req_ip(request), True, "生成一次性临时密码并强制下线")
    return {"ok": True, "temp_password": temp}
