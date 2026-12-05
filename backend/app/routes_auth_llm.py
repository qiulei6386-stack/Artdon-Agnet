"""Auth, Health, Server-side LLM config, and External System endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import create_jwt, require_user, verify_password
from .db import pool
from .events import get_redis
from .llm_service import test_provider

router = APIRouter(prefix="/api/v1", tags=["auth-llm"])


class LoginReq(BaseModel):
    username: str
    password: str


class ProviderUpdateReq(BaseModel):
    base_url: str | None = None
    api_key: str | None = None
    default_model: str | None = None


class TaskUpdateReq(BaseModel):
    mode: str
    provider: str
    model: str = ""


class SystemUpdateReq(BaseModel):
    endpoint_url: str
    status: str = "configured"


@router.get("/health")
def health():
    db_ok = False
    redis_ok = False
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                db_ok = cur.fetchone() is not None
    except Exception:
        db_ok = False
    try:
        redis_ok = bool(get_redis().ping())
    except Exception:
        redis_ok = False
    return {"ok": db_ok and redis_ok, "db": "ok" if db_ok else "error", "redis": "ok" if redis_ok else "error"}


@router.post("/auth/login")
def login(req: LoginReq):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT username, password_hash, role FROM users WHERE username = %s", (req.username,))
            user = cur.fetchone()
    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return {"token": create_jwt(user["username"], user["role"]), "username": user["username"], "role": user["role"]}


@router.get("/auth/me")
def me(user: dict = Depends(require_user)):
    return {"username": user["sub"], "role": user.get("role", "admin")}


@router.get("/llm/providers")
def list_providers(user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT provider, display_name, base_url, api_key, default_model, models_json, last_status FROM llm_providers ORDER BY provider")
            rows = cur.fetchall()
    return [
        {
            "provider": r["provider"],
            "display_name": r["display_name"],
            "base_url": r["base_url"],
            "has_key": bool(r["api_key"]),
            "default_model": r["default_model"],
            "models": r["models_json"],
            "last_status": r["last_status"],
        }
        for r in rows
    ]


@router.put("/llm/providers/{provider}")
def update_provider(provider: str, req: ProviderUpdateReq, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT provider FROM llm_providers WHERE provider = %s", (provider,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Unknown provider")
            if req.base_url is not None:
                cur.execute("UPDATE llm_providers SET base_url = %s, updated_at = NOW() WHERE provider = %s", (req.base_url.strip(), provider))
            if req.api_key is not None:
                cur.execute("UPDATE llm_providers SET api_key = %s, updated_at = NOW() WHERE provider = %s", (req.api_key.strip(), provider))
            if req.default_model is not None:
                cur.execute("UPDATE llm_providers SET default_model = %s, updated_at = NOW() WHERE provider = %s", (req.default_model.strip(), provider))
        conn.commit()
    return {"ok": True}


@router.post("/llm/providers/{provider}/test")
async def test_llm_provider(provider: str, user: dict = Depends(require_user)):
    try:
        return await test_provider(provider)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/llm/tasks")
def list_tasks(user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT task_key, task_name, mode, provider, model FROM llm_task_routes ORDER BY task_key")
            return cur.fetchall()


@router.put("/llm/tasks/{task_key}")
def update_task(task_key: str, req: TaskUpdateReq, user: dict = Depends(require_user)):
    if req.mode not in ("demo", "real"):
        raise HTTPException(status_code=400, detail="mode must be demo or real")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE llm_task_routes SET mode = %s, provider = %s, model = %s, updated_at = NOW()
                   WHERE task_key = %s RETURNING task_key""",
                (req.mode, req.provider, req.model.strip(), task_key),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Unknown task_key")
        conn.commit()
    return {"ok": True}


@router.get("/llm/usage")
def llm_usage(user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM llm_usage_logs ORDER BY id DESC LIMIT 50")
            return cur.fetchall()


@router.get("/systems")
def list_systems(user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT sys_key, display_name, description, endpoint_url, status, updated_at FROM system_configs ORDER BY sys_key")
            return cur.fetchall()


@router.put("/systems/{sys_key}")
def update_system(sys_key: str, req: SystemUpdateReq, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE system_configs SET endpoint_url = %s, status = %s, updated_at = NOW()
                   WHERE sys_key = %s RETURNING sys_key""",
                (req.endpoint_url.strip(), req.status, sys_key),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Unknown sys_key")
        conn.commit()
    return {"ok": True}
