"""LOCAL test login helper: password, then Google Authenticator when the account requires it.
On first use it binds the authenticator for that LOCAL account and keeps the secret in dev/.data/totp-<user>.txt (git-ignored);
later runs compute the 6-digit code from that file. Never point this at production."""
import base64
import hashlib
import hmac
import json
import os
import struct
import time
import urllib.error
import urllib.request

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data")


def totp(secret: str, at: float | None = None) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    d = hmac.new(key, struct.pack(">Q", int((at or time.time()) // 30)), hashlib.sha1).digest()
    o = d[-1] & 15
    return f"{(struct.unpack('>I', d[o:o + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def _post(api: str, path: str, body: dict, mfa: str = "") -> tuple[int, dict]:
    req = urllib.request.Request(api + path, method="POST", data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json", **({"X-MFA-Token": mfa} if mfa else {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def secret_file(user: str) -> str:
    return os.path.join(DATA, f"totp-{user}.txt")


def login(api: str, user: str, password: str, wrong_code_check=None) -> str:
    """Returns an access token. `api` is the base ending in /api/v1. `wrong_code_check(status)` is called after trying 000000."""
    s, r = _post(api, "/auth/login", {"username": user, "password": password})
    if s != 200:
        raise RuntimeError(f"login {user}: HTTP {s} {r.get('detail')}")
    if not r.get("mfa_required"):
        return r["token"]
    mt = r["mfa_token"]
    if r.get("mfa_setup_required"):
        secret = _post(api, "/auth/2fa/setup", {"mfa_token": mt}, mt)[1]["secret_manual"]
        os.makedirs(DATA, exist_ok=True)
        with open(secret_file(user), "w") as f:
            f.write(secret)
    else:
        if not os.path.exists(secret_file(user)):
            raise RuntimeError(f"{user} already has an authenticator bound but {secret_file(user)} is missing: reset the LOCAL database first")
        secret = open(secret_file(user)).read().strip()
    if wrong_code_check:
        wrong_code_check(_post(api, "/auth/2fa/verify", {"mfa_token": mt, "code": "000000"}, mt)[0])
    for _ in range(2):    # a code can be used once per 30-second step: if an earlier login just used it, wait for the next step
        s, r = _post(api, "/auth/2fa/verify", {"mfa_token": mt, "code": totp(secret)}, mt)
        if s == 200:
            return r["token"]
        time.sleep(31 - time.time() % 30)
    raise RuntimeError(f"2FA {user}: HTTP {s} {r.get('detail')}")
