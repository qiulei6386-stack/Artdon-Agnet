"""Server-side LLM caller (OpenAI, Gemini, Claude, OpenAI-compatible) with audit logging."""
import time
from typing import Any
import httpx
from .db import pool
from .gemini_guard import parse_gemini_usage, post_gemini_generate, thinking_gen_config
from .system_telemetry import track_llm_call


def _prov_headers(provider: str, api_key: str) -> dict[str, str]:
    if provider == "gemini":
        return {"x-goog-api-key": api_key, "content-type": "application/json"}
    if provider == "claude":
        return {"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    return {"authorization": f"Bearer {api_key}", "content-type": "application/json"}


async def test_provider(provider: str) -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM llm_providers WHERE provider = %s", (provider,))
            row = cur.fetchone()
    if not row:
        raise ValueError(f"Unknown provider: {provider}")
    base = (row["base_url"] or "").rstrip("/")
    key = row["api_key"] or ""
    if not base or not key:
        raise ValueError("请先填写 Base URL 和 API Key")

    url = f"{base}/models?pageSize=200" if provider == "gemini" else f"{base}/models"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(url, headers=_prov_headers(provider, key))
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
    data = resp.json()
    if provider == "gemini":
        models = [
            str(m.get("name", "")).replace("models/", "")
            for m in data.get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])
        ]
    else:
        models = [str(m.get("id", "")) for m in data.get("data", []) if m.get("id")]

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE llm_providers
                   SET models_json = %s::jsonb, last_status = %s, updated_at = NOW()
                   WHERE provider = %s""",
                (__import__("json").dumps(models[:100]), f"ok:可用（{len(models)} 个模型）", provider),
            )
        conn.commit()
    return {"ok": True, "models": models[:100], "count": len(models)}


async def run_task(task_key: str, system_prompt: str, user_prompt: str) -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM llm_task_routes WHERE task_key = %s", (task_key,))
            route = cur.fetchone()
            if not route or route["mode"] != "real":
                return {"used_llm": False, "reason": "demo_mode", "text": ""}
            cur.execute("SELECT * FROM llm_providers WHERE provider = %s", (route["provider"],))
            prov = cur.fetchone()
    if not prov or not prov["api_key"] or not prov["base_url"]:
        return {"used_llm": False, "reason": "provider_unconfigured", "text": ""}

    provider = prov["provider"]
    model = route["model"] or prov["default_model"]
    base = prov["base_url"].rstrip("/")
    headers = _prov_headers(provider, prov["api_key"])
    t0 = time.perf_counter()
    tin = tout = tth = 0
    err = ""
    text = ""
    ok = False
    try:
        with track_llm_call(provider, model, task_key):
            async with httpx.AsyncClient(timeout=45.0) as client:
                if provider == "gemini":
                    lvl = "MINIMAL" if task_key in ("enr", "cmd") else "LOW"
                    body = {
                        "systemInstruction": {"parts": [{"text": system_prompt}]},
                        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                        "generationConfig": thinking_gen_config(model, lvl, max_output_tokens=2400),
                    }
                    r = await post_gemini_generate(client, f"{base}/models/{model}:generateContent", prov["api_key"], body)
                    r.raise_for_status()
                    j = r.json()
                    parts = (((j.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or []
                    text = "".join(p.get("text", "") for p in parts)
                    tin, tout, tth, _ = parse_gemini_usage(j)
                elif provider == "claude":
                    body = {"model": model, "max_tokens": 2000, "system": system_prompt, "messages": [{"role": "user", "content": user_prompt}]}
                    r = await client.post(f"{base}/messages", headers=headers, json=body)
                    r.raise_for_status()
                    j = r.json()
                    text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
                    meta = j.get("usage") or {}
                    tin, tout = int(meta.get("input_tokens", 0)), int(meta.get("output_tokens", 0))
                else:
                    body = {"model": model, "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]}
                    r = await client.post(f"{base}/chat/completions", headers=headers, json=body)
                    r.raise_for_status()
                    j = r.json()
                    text = (((j.get("choices") or [{}])[0]).get("message") or {}).get("content", "")
                    meta = j.get("usage") or {}
                    tin, tout = int(meta.get("prompt_tokens", 0)), int(meta.get("completion_tokens", 0))
        ok = bool(text.strip())
    except Exception as exc:
        err = str(exc)[:220]
    ms = int((time.perf_counter() - t0) * 1000)

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO llm_usage_logs (task_key, provider, model, ok, latency_ms, tokens_in, tokens_out, thoughts_tokens, error)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (task_key, provider, model, ok, ms, tin, tout, tth, err),
            )
        conn.commit()
    return {"used_llm": ok, "reason": "" if ok else (err or "empty_output"), "text": text, "provider": provider, "model": model, "ms": ms}
