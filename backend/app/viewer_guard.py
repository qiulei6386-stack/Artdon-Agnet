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
    if not row or row["role"] == "super_admin":
        return False
    perms = effective_perms(row)
    # 逐账号直接授权：若该账号没有任何非查看（view_*）写权限，则统一拦截业务写请求
    if any(v for k, v in perms.items() if not k.startswith("view_")):
        return False
    return True


async def guard(request, call_next):
    if request.method in WRITE and await run_in_threadpool(viewer_blocked, request.method, request.url.path, request.headers.get("authorization", "")):
        return JSONResponse({"detail": "该账号目前仅有查看权限，未授权修改或执行操作（请联系管理员在权限表中单独授权）"}, status_code=403)
    return await call_next(request)
