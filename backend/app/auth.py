"""Authentication helpers: scrypt password hashing, scoped HMAC JWT, live RBAC/2FA verification."""
import base64
import hashlib
import hmac
import json
import os
import time
from typing import Callable
from fastapi import Depends, Header, HTTPException, status
from .auth_security import effective_perms, must_use_2fa
from .config import settings
from .country_scope import normalize_country_list
from .rbac_catalog import perm_display_name


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return base64.b64encode(salt).decode("ascii") + ":" + base64.b64encode(dk).decode("ascii")


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_b64, dk_b64 = stored.split(":", 1)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64u_enc(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_dec(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode(text + pad)


def create_jwt(
    username: str,
    role: str = "admin",
    *,
    uid: int = 0,
    ver: int = 1,
    mfa: bool = False,
    purpose: str = "access",
    ttl_seconds: int = 86400 * 7,
) -> str:
    header = _b64u_enc(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    body = {"uid": uid, "sub": username, "role": role, "ver": ver, "mfa": mfa, "purpose": purpose, "exp": int(time.time()) + ttl_seconds}
    payload = _b64u_enc(json.dumps(body, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(settings.jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64u_enc(sig)}"


def decode_jwt(token: str, expected_purpose: str = "access") -> dict:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("malformed token")
        signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
        expected_sig = hmac.new(settings.jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(_b64u_dec(parts[2]), expected_sig):
            raise ValueError("bad signature")
        payload = json.loads(_b64u_dec(parts[1]).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("expired")
        if payload.get("purpose", "access") != expected_purpose:
            raise ValueError("invalid token scope")
        return payload
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid token: {exc}")


def require_user(authorization: str = Header(default="")) -> dict:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    payload = decode_jwt(authorization[7:].strip(), expected_purpose="access")
    from .db import pool
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, username, display_name, email, role, status, permissions_json,
                          allowed_countries_json, require_2fa, totp_verified, token_version, source, gz_user_id, gz_dept
                   FROM users WHERE username = %s""",
                (payload["sub"],),
            )
            row = cur.fetchone()
    if not row or row["status"] != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号不存在或未启用")
    if int(payload.get("ver", 1)) != int(row["token_version"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录已失效，请重新登录")
    if must_use_2fa(row) and not payload.get("mfa"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="需要完成 Google 身份验证")
    perms = effective_perms(row)
    return {
        "uid": int(row["id"]),
        "sub": row["username"],
        "display_name": row["display_name"] or row["username"],
        "email": row["email"],
        "role": row["role"],
        "perms": perms,
        "allowed_countries": [] if row["role"] == "super_admin" else normalize_country_list(row.get("allowed_countries_json")),
        "require_2fa": must_use_2fa(row),
        "totp_verified": bool(row["totp_verified"]),
        "mfa": bool(payload.get("mfa")),
        "source": row["source"],
        "gz_user_id": int(row["gz_user_id"]) if row.get("gz_user_id") is not None else None,
        "gz_dept": row["gz_dept"],
    }


def actor_owner(user: dict) -> tuple[str, str, int | None]:
    """Return (username, display_name_or_username, gz_user_id) for the current authenticated reviewer."""
    sub = str((user or {}).get("sub") or "").strip()[:60]
    name = str((user or {}).get("display_name") or sub).strip()[:60] or sub
    raw_uid = (user or {}).get("gz_user_id")
    gz_uid = int(raw_uid) if raw_uid is not None else None
    return sub, name, gz_uid


def require_perm(perm: str) -> Callable[[dict], dict]:
    def _dep(user: dict = Depends(require_user)) -> dict:
        if not (user.get("perms") or {}).get(perm):
            raise HTTPException(status_code=403, detail=f"权限不足：需要【{perm_display_name(perm)}】权限")
        return user
    return _dep


def require_any_perm(*perms: str) -> Callable[[dict], dict]:
    def _dep(user: dict = Depends(require_user)) -> dict:
        up = user.get("perms") or {}
        if not any(up.get(p) for p in perms):
            names = " 或 ".join(perm_display_name(p) for p in perms)
            raise HTTPException(status_code=403, detail=f"权限不足：需要【{names}】权限")
        return user
    return _dep


def require_sync_token(x_sync_token: str = Header(default="")) -> str:
    if not x_sync_token or not hmac.compare_digest(x_sync_token, settings.erp_sync_token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid sync token")
    return x_sync_token


def require_worker_token(x_worker_token: str = Header(default="")) -> str:
    if not x_worker_token or not hmac.compare_digest(x_worker_token, settings.worker_token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid worker token")
    return x_worker_token
