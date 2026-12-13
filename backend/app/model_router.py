"""Unified AI Model Router: complexity/modality routing, primary+fallback, Redis concurrency, budget & cost tracking."""
from __future__ import annotations

import asyncio
from fnmatch import fnmatch
import time
from typing import Any
import httpx
import redis.asyncio as aioredis
from .config import settings
from .db import pool
from .gemini_guard import parse_gemini_usage, post_gemini_generate, thinking_gen_config
from .orch_store import get_agent, list_policies

_REDIS: aioredis.Redis | None = None
_SEMS: dict[str, asyncio.Semaphore] = {}


def _redis() -> aioredis.Redis:
    global _REDIS
    if _REDIS is None:
        _REDIS = aioredis.from_url(settings.redis_url, decode_responses=True, socket_timeout=1.5)
    return _REDIS


async def redis_health() -> dict[str, Any]:
    try:
        r = _redis()
        pong = await r.ping()
        return {"ok": bool(pong), "url": settings.redis_url.split("@")[-1]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:120]}


def _active_providers() -> dict[str, dict[str, Any]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT provider, display_name, base_url, api_key, default_model, models_json, last_status FROM llm_providers")
        rows = cur.fetchall()
    return {
        r["provider"]: r for r in rows
        if (r.get("api_key") or "").strip() and (r.get("base_url") or "").strip()
    }


def resolve_route(agent_key: str, *, complexity: str = "", modality: str = "", snapshot: dict | None = None) -> dict[str, Any]:
    provs = _active_providers()
    snap_ag = (snapshot or {}).get(agent_key) if isinstance(snapshot, dict) else None
    ag = snap_ag or get_agent(agent_key) or {}
    comp = (complexity or ag.get("complexity") or "medium").lower()
    mod = (modality or ag.get("modality") or "text").lower()

    def _pick(p_key: str, m_name: str) -> tuple[str, str]:
        p = provs.get(p_key)
        if not p:
            return ("", "")
        return p_key, (m_name or p.get("default_model") or "").strip()

    pp, pm = _pick(ag.get("primary_provider") or "", ag.get("primary_model") or "")
    fp, fm = _pick(ag.get("fallback_provider") or "", ag.get("fallback_model") or "")
    if not pp and provs:
        order = ("openai", "gemini", "claude", "compat") if comp == "high" or mod == "vision" else ("gemini", "openai", "claude", "compat")
        for k in order:
            if k in provs:
                pp, pm = _pick(k, "")
                break
    if not fp and provs:
        for k in provs:
            if k != pp:
                fp, fm = _pick(k, "")
                break
    return {
        "agent_key": agent_key, "complexity": comp, "modality": mod,
        "primary_provider": pp, "primary_model": pm,
        "fallback_provider": fp, "fallback_model": fm,
        "timeout_s": int(ag.get("timeout_s") or 45),
        "max_tokens": int(ag.get("max_tokens") or 2048),
    }


def estimate_cost_usd(provider: str, model: str, tokens_in: int, tokens_out: int, thoughts_tokens: int = 0) -> float:
    pols = list_policies()
    m_low, p_low = (model or "").lower(), (provider or "").lower()
    best: dict[str, Any] | None = None
    best_len = -1
    for p in pols:
        if not p.get("enabled") or p.get("policy_key") == "global_budget":
            continue
        pp = (p.get("provider") or "").lower()
        pat = (p.get("model_pattern") or "*").lower()
        if pp in ("*", p_low) and fnmatch(m_low, pat) and len(pat) > best_len:
            best, best_len = p, len(pat)
    in_rate = float((best or {}).get("input_usd_per_1m") or 0)
    out_rate = float((best or {}).get("output_usd_per_1m") or 0)
    bill_out = max(0, int(tokens_out)) + max(0, int(thoughts_tokens))
    return round((max(0, int(tokens_in)) * in_rate + bill_out * out_rate) / 1_000_000.0, 6)


def check_budget(agent_key: str) -> tuple[bool, str]:
    pols = {p["policy_key"]: p for p in list_policies()}
    gb = pols.get("global_budget") or {}
    ag = get_agent(agent_key) or {}
    if ag and not ag.get("enabled", True):
        return False, f"Agent '{agent_key}' 已被管理员停用"
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT
                 COALESCE(SUM(cost_usd) FILTER (WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date), 0) AS day_usd,
                 COALESCE(SUM(cost_usd) FILTER (WHERE date_trunc('month', created_at AT TIME ZONE 'Asia/Shanghai') = date_trunc('month', NOW() AT TIME ZONE 'Asia/Shanghai')), 0) AS mon_usd,
                 COALESCE(SUM(cost_usd) FILTER (WHERE agent_key=%s AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date), 0) AS ag_usd
               FROM wf_model_calls WHERE ok = TRUE""",
            (agent_key,),
        )
        r = cur.fetchone() or {}
    if gb.get("enabled", True):
        d_lim, m_lim = float(gb.get("daily_budget_usd") or 0), float(gb.get("monthly_budget_usd") or 0)
        if d_lim > 0 and float(r.get("day_usd") or 0) >= d_lim:
            return False, f"已达全局每日预算上限（${float(r['day_usd']):.2f} / ${d_lim:.2f}）"
        if m_lim > 0 and float(r.get("mon_usd") or 0) >= m_lim:
            return False, f"已达全局每月预算上限（${float(r['mon_usd']):.2f} / ${m_lim:.2f}）"
    ag_lim = float(ag.get("daily_budget_usd") or 0)
    if ag_lim > 0 and float(r.get("ag_usd") or 0) >= ag_lim:
        return False, f"已达 Agent '{agent_key}' 每日预算上限（${float(r['ag_usd']):.2f} / ${ag_lim:.2f}）"
    return True, ""


def _record_call(
    *, task_id: int | None, node_id: int | None, agent_key: str, provider: str, model: str,
    modality: str, is_fallback: bool, ok: bool, ms: int, tin: int, tout: int, tth: int, cost: float, err: str,
) -> None:
    try:
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """INSERT INTO wf_model_calls
                   (task_id, node_id, agent_key, provider, model, modality, is_fallback, ok,
                    latency_ms, tokens_in, tokens_out, thoughts_tokens, cost_usd, error)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (task_id, node_id, agent_key, provider, model, modality, is_fallback, ok,
                 ms, tin, tout, tth, cost, (err or "")[:220]),
            )
            cur.execute(
                """INSERT INTO llm_usage_logs
                   (task_key, provider, model, ok, latency_ms, tokens_in, tokens_out, thoughts_tokens, error)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (f"orch:{agent_key}", provider, model, ok, ms, tin, tout, tth, (err or "")[:220]),
            )
            conn.commit()
    except Exception:
        pass


async def _acquire_slot(provider: str, limit: int) -> tuple[bool, asyncio.Semaphore]:
    sem = _SEMS.setdefault(provider, asyncio.Semaphore(max(1, limit)))
    await sem.acquire()
    try:
        r = _redis()
        key = f"wf:conc:{provider}"
        val = await r.incr(key)
        await r.expire(key, 120)
        if val > limit + 4:
            await r.decr(key)
        return True, sem
    except Exception:
        return False, sem


async def _release_slot(provider: str, used_redis: bool, sem: asyncio.Semaphore) -> None:
    sem.release()
    if used_redis:
        try:
            r = _redis()
            cur = await r.decr(f"wf:conc:{provider}")
            if cur < 0:
                await r.set(f"wf:conc:{provider}", 0, ex=60)
        except Exception:
            pass


async def _call_once(
    prov: dict[str, Any], model: str, sys_p: str, usr_p: str,
    *, complexity: str, json_mode: bool, max_tokens: int, timeout_s: int,
    images: list[dict[str, str]] | None = None,
) -> tuple[str, int, int, int]:
    pname, base, key = prov["provider"], prov["base_url"].rstrip("/"), prov["api_key"]
    imgs = [im for im in (images or []) if isinstance(im, dict) and im.get("b64")]
    async with httpx.AsyncClient(timeout=float(timeout_s)) as client:
        if pname == "gemini":
            lvl = "MINIMAL" if complexity == "low" else "LOW"
            gc = thinking_gen_config(model, lvl, max_output_tokens=max_tokens, json_mode=json_mode)
            u_parts: list[dict[str, Any]] = [{"text": usr_p}] + [
                {"inlineData": {"mimeType": im.get("mime") or "image/png", "data": im["b64"]}} for im in imgs
            ]
            body: dict[str, Any] = {
                "contents": [{"role": "user", "parts": u_parts}],
                "generationConfig": gc,
            }
            if sys_p.strip():
                body["systemInstruction"] = {"parts": [{"text": sys_p}]}
            r = await post_gemini_generate(client, f"{base}/models/{model}:generateContent", key, body)
            if r.status_code >= 400:
                raise RuntimeError(f"Gemini HTTP {r.status_code}: {r.text[:160]}")
            j = r.json()
            parts = (((j.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or []
            txt = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            tin, tout, tth, _ = parse_gemini_usage(j)
            return txt, tin, tout, tth
        if pname == "claude":
            c_blocks: list[dict[str, Any]] = [
                {"type": "image", "source": {"type": "base64", "media_type": im.get("mime") or "image/png", "data": im["b64"]}}
                for im in imgs
            ] + [{"type": "text", "text": usr_p}]
            body = {"model": model, "max_tokens": max_tokens, "system": sys_p,
                    "messages": [{"role": "user", "content": c_blocks if imgs else usr_p}]}
            r = await client.post(f"{base}/messages", headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}, json=body)
            if r.status_code >= 400:
                raise RuntimeError(f"Claude HTTP {r.status_code}: {r.text[:160]}")
            j = r.json()
            txt = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
            um = j.get("usage") or {}
            return txt, int(um.get("input_tokens") or 0), int(um.get("output_tokens") or 0), 0
        u_content: Any = (
            [{"type": "text", "text": usr_p}] + [
                {"type": "image_url", "image_url": {"url": f"data:{im.get('mime') or 'image/png'};base64,{im['b64']}"}}
                for im in imgs
            ]
        ) if imgs else usr_p
        body = {"model": model, "messages": ([{"role": "system", "content": sys_p}] if sys_p.strip() else []) + [{"role": "user", "content": u_content}]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if not model.lower().startswith(("gpt-6", "o1", "o3")):
            body["max_tokens"] = max_tokens
        r = await client.post(f"{base}/chat/completions", headers={"authorization": f"Bearer {key}", "content-type": "application/json"}, json=body)
        if r.status_code >= 400:
            raise RuntimeError(f"OpenAI HTTP {r.status_code}: {r.text[:160]}")
        j = r.json()
        txt = str((((j.get("choices") or [{}])[0]).get("message") or {}).get("content") or "")
        um = j.get("usage") or {}
        det = um.get("completion_tokens_details") or {}
        return txt, int(um.get("prompt_tokens") or 0), int(um.get("completion_tokens") or 0), int(det.get("reasoning_tokens") or 0)


async def invoke_model(
    agent_key: str, system_prompt: str, user_prompt: str, *,
    task_id: int | None = None, node_id: int | None = None, complexity: str = "",
    modality: str = "text", json_mode: bool = False, max_tokens: int | None = None,
    timeout_s: int | None = None, snapshot: dict | None = None, images: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    allowed, reason = check_budget(agent_key)
    if not allowed:
        return {"ok": False, "text": "", "provider": "", "model": "", "is_fallback": False,
                "latency_ms": 0, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0, "error": reason}
    route = resolve_route(agent_key, complexity=complexity, modality=modality, snapshot=snapshot)
    provs = _active_providers()
    pols = {p["policy_key"]: p for p in list_policies()}
    conc = int((pols.get("global_budget") or {}).get("max_concurrency") or 6)
    attempts = [(route["primary_provider"], route["primary_model"], False)]
    if route["fallback_provider"] and (route["fallback_provider"], route["fallback_model"]) != (route["primary_provider"], route["primary_model"]):
        attempts.append((route["fallback_provider"], route["fallback_model"], True))
    last_err = "未配置可用模型提供商"
    for p_key, m_name, is_fb in attempts:
        prov = provs.get(p_key)
        if not prov or not m_name:
            continue
        t0 = time.perf_counter()
        used_r, sem = await _acquire_slot(p_key, conc)
        try:
            txt, tin, tout, tth = await _call_once(
                prov, m_name, system_prompt, user_prompt,
                complexity=route["complexity"], json_mode=json_mode,
                max_tokens=max_tokens or route["max_tokens"], timeout_s=timeout_s or route["timeout_s"],
                images=images,
            )
            ms = int((time.perf_counter() - t0) * 1000)
            cost = estimate_cost_usd(p_key, m_name, tin, tout, tth)
            _record_call(task_id=task_id, node_id=node_id, agent_key=agent_key, provider=p_key, model=m_name,
                         modality=modality, is_fallback=is_fb, ok=True, ms=ms, tin=tin, tout=tout, tth=tth, cost=cost, err="")
            return {"ok": True, "text": txt, "provider": p_key, "model": m_name, "is_fallback": is_fb,
                    "latency_ms": ms, "tokens_in": tin, "tokens_out": tout, "thoughts_tokens": tth, "cost_usd": cost, "error": ""}
        except Exception as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            last_err = str(exc)[:220]
            _record_call(task_id=task_id, node_id=node_id, agent_key=agent_key, provider=p_key, model=m_name,
                         modality=modality, is_fallback=is_fb, ok=False, ms=ms, tin=0, tout=0, tth=0, cost=0.0, err=last_err)
        finally:
            await _release_slot(p_key, used_r, sem)
    return {"ok": False, "text": "", "provider": route["primary_provider"], "model": route["primary_model"],
            "is_fallback": len(attempts) > 1, "latency_ms": 0, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0, "error": last_err}


async def router_stats() -> dict[str, Any]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*) FILTER (WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date) AS today_tasks,
                   COUNT(*) FILTER (WHERE status = 'running') AS running_tasks,
                   COUNT(*) FILTER (WHERE status = 'waiting_approval') AS waiting_tasks
            FROM wf_tasks""")
        tk = dict(cur.fetchone() or {})
        cur.execute("SELECT COUNT(*) AS active_nodes FROM wf_task_nodes WHERE status = 'running'")
        tk["active_nodes"] = int((cur.fetchone() or {}).get("active_nodes") or 0)
        cur.execute("""
            SELECT
              COALESCE(SUM(tokens_in + tokens_out + thoughts_tokens) FILTER (WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date), 0) AS today_tokens,
              COALESCE(SUM(cost_usd) FILTER (WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date), 0) AS today_cost_usd,
              COALESCE(SUM(cost_usd) FILTER (WHERE date_trunc('month', created_at AT TIME ZONE 'Asia/Shanghai') = date_trunc('month', NOW() AT TIME ZONE 'Asia/Shanghai')), 0) AS month_cost_usd,
              COALESCE(AVG(latency_ms) FILTER (WHERE ok), 0)::int AS avg_latency_ms,
              COUNT(*) AS total_calls,
              COUNT(*) FILTER (WHERE ok) AS ok_calls
            FROM wf_model_calls""")
        cs = dict(cur.fetchone() or {})
        cur.execute("""
            SELECT provider, model, COUNT(*) AS calls, COUNT(*) FILTER (WHERE ok) AS ok_calls,
                   COALESCE(SUM(tokens_in + tokens_out + thoughts_tokens), 0) AS tokens,
                   COALESCE(SUM(cost_usd), 0)::float AS cost_usd,
                   COALESCE(AVG(latency_ms), 0)::int AS avg_ms
            FROM wf_model_calls GROUP BY 1, 2 ORDER BY calls DESC LIMIT 20""")
        by_model = [dict(r) for r in cur.fetchall()]
        cur.execute("""
            SELECT agent_key, COUNT(*) AS calls, COUNT(*) FILTER (WHERE ok) AS ok_calls,
                   COALESCE(SUM(tokens_in + tokens_out + thoughts_tokens), 0) AS tokens,
                   COALESCE(SUM(cost_usd), 0)::float AS cost_usd
            FROM wf_model_calls GROUP BY 1 ORDER BY cost_usd DESC, calls DESC""")
        by_agent = [dict(r) for r in cur.fetchall()]
    tot_c = int(cs.get("total_calls") or 0)
    cs["success_rate_pct"] = round(int(cs.get("ok_calls") or 0) * 100.0 / tot_c, 1) if tot_c else 100.0
    cs["today_cost_usd"] = round(float(cs.get("today_cost_usd") or 0), 6)
    cs["month_cost_usd"] = round(float(cs.get("month_cost_usd") or 0), 6)
    return {"tasks": tk, "calls": cs, "by_model": by_model, "by_agent": by_agent, "redis": await redis_health()}
