"""Read-only guard for the 'viewer' role: any write request (POST / PUT / PATCH / DELETE) under /api/v1 is refused with 403,
except the viewer's own account and personal workspace. Checked centrally so new routes are covered without per-route changes.
The role is read from the database on each write, so a role change applies to existing sessions immediately."""
import re
from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from .auth import decode_jwt
from .auth_security import effective_perms
from .db import pool

WRITE = {"POST", "PUT", "PATCH", "DELETE"}
# 只读访客仍可：改自己的密码 / 绑定 2FA、保存自己的画布布局、使用自己的 GPT Agent 会话（由 route 的 agent_gpt_chat 校验）；Meta Webhook 不带 Bearer
ALLOW = re.compile(r"^/api/v1/(auth/|workflows/[^/]+/layout$|agent/(conversations|messages|files)(/|$)|whatsapp/webhook$)")


def viewer_blocked(method: str, path: str, authorization: str) -> bool:
    if method not in WRITE or not path.startswith("/api/v1/") or ALLOW.match(path) or not authorization.startswith("Bearer "):
        return False
    try:
        sub = decode_jwt(authorization[7:].strip(), expected_purpose="access")["sub"]
    except HTTPException:
        return False          # 令牌无效：交给路由自己返回 401
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT role, permissions_json FROM users WHERE username = %s", (sub,))
            row = cur.fetchone()
    if not row or row["role"] != "viewer":
        return False
    perms = effective_perms(row)
    # 若管理员给只读访客单独授予或调整了非 GPT 写权限，交给路由级 require_perm 精细拦截
    if any(v for k, v in perms.items() if k != "agent_gpt_chat"):
        return False
    return True


async def guard(request, call_next):
    if request.method in WRITE and await run_in_threadpool(viewer_blocked, request.method, request.url.path, request.headers.get("authorization", "")):
        return JSONResponse({"detail": "只读访客账号只能查看，不能修改数据（如需操作请联系管理员调整角色）"}, status_code=403)
    return await call_next(request)
