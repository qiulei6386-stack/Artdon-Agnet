"""Security core: RBAC permissions, encrypted TOTP (Google Authenticator), recovery codes, rate limit, and audit log."""
import base64
import hashlib
import hmac
import io
import os
import secrets
import struct
import time
from typing import Any
from urllib.parse import quote
from cryptography.fernet import Fernet
import segno
from .config import settings

ALL_PERMS = (
    "can_manage_users",
    "can_manage_llm",
    "can_onboard_crm",
    "can_approve_quote",
    "can_send_outreach",
    "can_run_discovery",
    "can_run_research",
    "can_edit_workflows",
)

ROLE_PERMS: dict[str, dict[str, bool]] = {
    "super_admin": {p: True for p in ALL_PERMS},
    "admin": {p: True for p in ALL_PERMS},
    "manager": {
        "can_manage_users": False, "can_manage_llm": False, "can_onboard_crm": True,
        "can_approve_quote": True, "can_send_outreach": True, "can_run_discovery": True,
        "can_run_research": True, "can_edit_workflows": True,
    },
    "sales": {
        "can_manage_users": False, "can_manage_llm": False, "can_onboard_crm": False,
        "can_approve_quote": False, "can_send_outreach": True, "can_run_discovery": True,
        "can_run_research": True, "can_edit_workflows": True,
    },
    "engineer": {
        "can_manage_users": False, "can_manage_llm": False, "can_onboard_crm": False,
        "can_approve_quote": False, "can_send_outreach": False, "can_run_discovery": False,
        "can_run_research": True, "can_edit_workflows": True,
    },
    "viewer": {p: False for p in ALL_PERMS},
}

PRIVILEGED_ROLES = {"super_admin", "admin", "manager"}
PRIVILEGED_PERMS = {"can_manage_users", "can_manage_llm", "can_onboard_crm", "can_approve_quote"}


def effective_perms(user_row: dict[str, Any]) -> dict[str, bool]:
    role = user_row.get("role") or "viewer"
    base = dict(ROLE_PERMS.get(role, ROLE_PERMS["viewer"]))
    if role == "super_admin":
        return {p: True for p in ALL_PERMS}
    overrides = user_row.get("permissions_json") or {}
    for k, v in overrides.items():
        if k in base and isinstance(v, bool):
            base[k] = v
    return base


def must_use_2fa(user_row: dict[str, Any]) -> bool:
    if bool(user_row.get("require_2fa")):
        return True
    if (user_row.get("role") or "") in PRIVILEGED_ROLES:
        return True
    perms = effective_perms(user_row)
    return any(perms.get(p) for p in PRIVILEGED_PERMS)


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(("totp-v1:" + settings.jwt_secret).encode("utf-8")).digest())
    return Fernet(key)


def encrypt_secret(raw: str) -> str:
    return _fernet().encrypt(raw.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str) -> str:
    if not token:
        return ""
    return _fernet().decrypt(token.encode("ascii")).decode("utf-8")


def generate_totp_secret() -> str:
    return base32_encode(os.urandom(20))


def base32_encode(raw: bytes) -> str:
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def _totp_at(secret: str, step: int) -> str:
    pad = "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode((secret + pad).upper(), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[off:off + 4])[0] & 0x7FFFFFFF
    return f"{code % 1_000_000:06d}"


def verify_totp(secret: str, code: str, last_step: int = 0) -> int | None:
    clean = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(clean) != 6 or not secret:
        return None
    now_step = int(time.time()) // 30
    for delta in (-1, 0, 1):
        step = now_step + delta
        if step <= last_step:
            continue
        if hmac.compare_digest(_totp_at(secret, step), clean):
            return step
    return None


def build_otpauth_uri(username: str, secret: str, issuer: str = "Artdon AI Workflow") -> str:
    lbl = quote(f"{issuer}:{username}", safe=":")
    return f"otpauth://totp/{lbl}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"


def render_qr_svg(uri: str) -> str:
    qr = segno.make(uri, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=4, border=2, xmldecl=False, dark="#0f172a", light="#ffffff")
    return buf.getvalue().decode("utf-8")


def generate_recovery_codes() -> tuple[list[str], list[str]]:
    codes, hashes = [], []
    for _ in range(8):
        raw = secrets.token_hex(4).upper()
        formatted = f"{raw[:4]}-{raw[4:]}"
        codes.append(formatted)
        hashes.append(hash_recovery(formatted))
    return codes, hashes


def hash_recovery(code: str) -> str:
    norm = code.replace("-", "").strip().upper()
    return hashlib.sha256(("rec-v1:" + settings.jwt_secret + ":" + norm).encode("utf-8")).hexdigest()


def consume_recovery(code: str, hashes: list[str]) -> list[str] | None:
    target = hash_recovery(code)
    for i, h in enumerate(hashes or []):
        if hmac.compare_digest(h, target):
            return hashes[:i] + hashes[i + 1:]
    return None


def check_rate_limit(scope: str, key: str, limit: int = 5) -> bool:
    try:
        from .events import get_redis
        cnt = get_redis().get(f"rl:{scope}:{key}")
        return int(cnt or 0) < limit
    except Exception:
        return True


def record_failure(scope: str, key: str, ttl: int = 900) -> None:
    try:
        from .events import get_redis
        r = get_redis()
        k = f"rl:{scope}:{key}"
        v = r.incr(k)
        if v == 1:
            r.expire(k, ttl)
    except Exception:
        pass


def clear_failures(scope: str, key: str) -> None:
    try:
        from .events import get_redis
        get_redis().delete(f"rl:{scope}:{key}")
    except Exception:
        pass


def log_audit(actor: str, action: str, target: str = "", ip: str = "", ok: bool = True, detail: str = "") -> None:
    try:
        from .db import pool
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO auth_audit_logs (actor, action, target, ip, ok, detail) VALUES (%s,%s,%s,%s,%s,%s)",
                    (actor[:80], action[:60], target[:80], ip[:64], ok, detail[:300]),
                )
            conn.commit()
    except Exception:
        pass
