"""Authentication routes: password login (two-stage MFA), registration, Google Authenticator 2FA, and Google OIDC."""
import json
import re
from typing import Any
import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from .auth import create_jwt, decode_jwt, hash_password, require_user, verify_password
from .auth_security import (
    build_otpauth_uri, check_rate_limit, clear_failures, consume_recovery, decrypt_secret,
    effective_perms, encrypt_secret, generate_recovery_codes, generate_totp_secret, log_audit,
    must_use_2fa, record_failure, render_qr_svg, verify_totp,
)
from .config import settings
from .db import pool

router = APIRouter(prefix="/api/v1", tags=["auth-2fa"])
USER_RE = re.compile(r"^[a-zA-Z0-9._-]{3,32}$")


def req_ip(req: Request) -> str:
    return (req.headers.get("x-real-ip") or req.headers.get("x-forwarded-for") or (req.client.host if req.client else "")).split(",")[0].strip()


class LoginReq(BaseModel):
    username: str
    password: str


class RegisterReq(BaseModel):
    username: str
    password: str
    display_name: str = ""
    email: str = ""


class MfaVerifyReq(BaseModel):
    mfa_token: str = ""
    code: str


class GoogleLoginReq(BaseModel):
    id_token: str


def _get_user(username: str) -> dict[str, Any] | None:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE username = %s", (username,))
            return cur.fetchone()


def _resolve_mfa(authorization: str, x_mfa_token: str, body_token: str = "") -> dict[str, Any]:
    tok = (x_mfa_token or body_token or "").strip()
    if tok:
        p = decode_jwt(tok, expected_purpose="mfa_only")
    elif authorization.startswith("Bearer "):
        p = decode_jwt(authorization[7:].strip(), expected_purpose="access")
    else:
        raise HTTPException(status_code=401, detail="缺少身份验证令牌")
    u = _get_user(p["sub"])
    if not u or u["status"] != "active" or int(p.get("ver", 1)) != int(u["token_version"]):
        raise HTTPException(status_code=401, detail="会话已失效，请重新登录")
    return u


def _issue_session(u: dict[str, Any], *, mfa: bool) -> dict[str, Any]:
    perms = effective_perms(u)
    tok = create_jwt(u["username"], u["role"], uid=int(u["id"]), ver=int(u["token_version"]), mfa=mfa, purpose="access")
    return {
        "token": tok, "uid": int(u["id"]), "username": u["username"], "display_name": u["display_name"] or u["username"],
        "role": u["role"], "perms": perms, "require_2fa": must_use_2fa(u), "totp_verified": bool(u["totp_verified"]), "mfa": mfa,
    }


def req_ua(req: Request) -> str:
    return (req.headers.get("user-agent") or "")[:240]


def _audit_auth(req: Request, actor: str, action: str, target: str, ok: bool, detail: str, u: dict[str, Any] | None = None, status_code: int = 200) -> None:
    req.state.audit_logged = True
    log_audit(
        actor, action, target, req_ip(req), ok, detail,
        user_id=int(u["id"]) if (u and u.get("id")) else None,
        actor_name=(u.get("display_name") or u.get("username") or actor) if u else actor,
        category="auth", module="system", method=req.method, path=req.url.path,
        status_code=status_code, user_agent=req_ua(req),
    )


@router.post("/auth/login")
def login(req: LoginReq, request: Request):
    uname, ip = req.username.strip(), req_ip(request)
    rl_key = f"login:{uname}:{ip}"
    if not check_rate_limit("login", rl_key):
        _audit_auth(request, uname, "login_locked", uname, False, "超过失败次数限制", status_code=429)
        raise HTTPException(status_code=429, detail="失败次数过多，请 15 分钟后再试")
    u = _get_user(uname)
    if not u or not verify_password(req.password, u["password_hash"]):
        record_failure("login", rl_key)
        _audit_auth(request, uname, "login_fail", uname, False, "账号或密码错误", u, status_code=401)
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if u["status"] == "pending_approval":
        _audit_auth(request, uname, "login_fail", uname, False, "账号待审批", u, status_code=403)
        raise HTTPException(status_code=403, detail="账号待管理员审批启用")
    if u["status"] != "active":
        _audit_auth(request, uname, "login_fail", uname, False, "账号已停用", u, status_code=403)
        raise HTTPException(status_code=403, detail="账号已停用")
    clear_failures("login", rl_key)
    if must_use_2fa(u) or bool(u["totp_verified"]):
        mfa_tok = create_jwt(u["username"], u["role"], uid=int(u["id"]), ver=int(u["token_version"]), mfa=False, purpose="mfa_only", ttl_seconds=300)
        _audit_auth(request, uname, "login_mfa_challenge", uname, True, "已通过密码，等待 Google 验证", u)
        return {"mfa_required": True, "mfa_setup_required": not bool(u["totp_verified"]), "mfa_token": mfa_tok, "username": u["username"], "role": u["role"]}
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET last_login_at = NOW() WHERE id = %s", (u["id"],))
        conn.commit()
    _audit_auth(request, uname, "login_ok", uname, True, "密码登录成功", u)
    return _issue_session(u, mfa=False)


@router.post("/auth/logout")
def logout(request: Request, user: dict = Depends(require_user)):
    _audit_auth(request, user["sub"], "logout", user["sub"], True, "用户主动退出登录", {"id": user["uid"], "username": user["sub"], "display_name": user.get("display_name")})
    return {"ok": True}


@router.post("/auth/register")
def register(req: RegisterReq, request: Request):
    uname, ip = req.username.strip(), req_ip(request)
    if not USER_RE.fullmatch(uname):
        raise HTTPException(status_code=400, detail="账号名需 3–32 位字母、数字、点或下划线")
    pw = req.password
    if len(pw) < 10 or not any(c.isalpha() for c in pw) or not any(c.isdigit() for c in pw):
        raise HTTPException(status_code=400, detail="密码至少 10 位且需同时包含字母与数字")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE lower(username) = lower(%s)", (uname,))
            if cur.fetchone():
                raise HTTPException(status_code=409, detail="该账号已存在")
            cur.execute(
                """INSERT INTO users (username, display_name, email, password_hash, role, status, source, permissions_json, perms_initialized)
                   VALUES (%s,%s,%s,%s,'member','pending_approval','register','{}'::jsonb,TRUE) RETURNING id""",
                (uname, req.display_name.strip() or uname, req.email.strip().lower(), hash_password(pw)),
            )
            uid = int(cur.fetchone()["id"])
        conn.commit()
    _audit_auth(request, uname, "register", uname, True, f"新注册待审批 uid={uid}", {"id": uid, "username": uname, "display_name": req.display_name.strip() or uname})
    return {"ok": True, "uid": uid, "status": "pending_approval", "message": "注册已提交，等待管理员审批后可登录"}


@router.post("/auth/2fa/setup")
def setup_2fa(request: Request, authorization: str = Header(default=""), x_mfa_token: str = Header(default=""), body: dict[str, Any] | None = None):
    u = _resolve_mfa(authorization, x_mfa_token, (body or {}).get("mfa_token", ""))
    if u["totp_verified"] and u["totp_secret_enc"]:
        raise HTTPException(status_code=400, detail="该账号已绑定 Google 身份验证器；如需更换请联系管理员重置 2FA")
    sec = decrypt_secret(u["totp_secret_enc"]) if u["totp_secret_enc"] else generate_totp_secret()
    if not u["totp_secret_enc"]:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET totp_secret_enc = %s WHERE id = %s", (encrypt_secret(sec), u["id"]))
            conn.commit()
        _audit_auth(request, u["username"], "2fa_setup", u["username"], True, "生成 2FA 绑定二维码", u)
    uri = build_otpauth_uri(u["username"], sec)
    return {"username": u["username"], "otpauth_uri": uri, "secret_manual": sec, "qr_svg": render_qr_svg(uri), "issuer": "Artdon AI Workflow"}


@router.post("/auth/2fa/verify")
def verify_2fa(req: MfaVerifyReq, request: Request, authorization: str = Header(default=""), x_mfa_token: str = Header(default="")):
    ip = req_ip(request)
    u = _resolve_mfa(authorization, x_mfa_token, req.mfa_token)
    rl_key = f"2fa:{u['username']}:{ip}"
    if not check_rate_limit("2fa", rl_key):
        _audit_auth(request, u["username"], "2fa_locked", u["username"], False, "2FA 失败次数过多", u, status_code=429)
        raise HTTPException(status_code=429, detail="验证码失败次数过多，请 15 分钟后再试")
    sec = decrypt_secret(u["totp_secret_enc"])
    if not sec:
        raise HTTPException(status_code=400, detail="尚未生成 2FA 密钥，请先扫描二维码")
    step = verify_totp(sec, req.code, int(u["last_totp_step"] or 0))
    new_hashes = None
    used_recovery = False
    if step is None:
        rem = consume_recovery(req.code, u["totp_recovery_hashes"] or [])
        if rem is None:
            record_failure("2fa", rl_key)
            _audit_auth(request, u["username"], "2fa_fail", u["username"], False, "验证码无效或已重放", u, status_code=401)
            raise HTTPException(status_code=401, detail="Google 验证码无效或已过期")
        new_hashes, used_recovery = rem, True
    clear_failures("2fa", rl_key)
    first_bind = not bool(u["totp_verified"])
    issued_codes: list[str] = []
    if first_bind:
        issued_codes, new_hashes = generate_recovery_codes()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE users SET totp_verified = TRUE,
                       last_totp_step = COALESCE(%s, last_totp_step),
                       totp_recovery_hashes = COALESCE(%s::jsonb, totp_recovery_hashes),
                       last_login_at = NOW()
                   WHERE id = %s""",
                (step, json.dumps(new_hashes) if new_hashes is not None else None, u["id"]),
            )
        conn.commit()
    u["totp_verified"] = True
    _audit_auth(request, u["username"], "2fa_ok", u["username"], True, "备用恢复码" if used_recovery else ("首次绑定完成" if first_bind else "TOTP 验证通过"), u)
    res = _issue_session(u, mfa=True)
    if issued_codes:
        res["recovery_codes"] = issued_codes
    return res


@router.post("/auth/google")
async def google_login(req: GoogleLoginReq, request: Request):
    ip = req_ip(request)
    if not settings.google_client_id:
        raise HTTPException(status_code=400, detail="尚未配置 Google OIDC Client ID（请使用账号密码 + Google 验证器登录）")
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": req.id_token})
    if r.status_code != 200:
        raise HTTPException(status_code=401, detail="Google 身份令牌校验失败")
    info = r.json()
    if info.get("aud") != settings.google_client_id or info.get("email_verified") not in (True, "true"):
        raise HTTPException(status_code=401, detail="Google 账号应用不匹配或邮箱未验证")
    sub, eml = info.get("sub", ""), (info.get("email") or "").lower()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE (google_sub <> '' AND google_sub = %s) OR (email <> '' AND lower(email) = %s) LIMIT 1", (sub, eml))
            u = cur.fetchone()
            if not u:
                _audit_auth(request, eml, "google_unmatched", eml, False, "未在授权白名单中找到该 Google 邮箱", status_code=403)
                raise HTTPException(status_code=403, detail="该 Google 邮箱未绑定本系统账号，请管理员先创建并授权")
            if u["status"] != "active":
                raise HTTPException(status_code=403, detail="账号待审批或已停用")
            cur.execute("UPDATE users SET google_sub = %s, google_email = %s, last_login_at = NOW() WHERE id = %s", (sub, eml, u["id"]))
        conn.commit()
    _audit_auth(request, u["username"], "google_ok", eml, True, "Google SSO 验证通过", u)
    return _issue_session(u, mfa=True)


@router.get("/auth/me")
def me(user: dict = Depends(require_user)):
    return user
