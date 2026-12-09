"""Shared Gemini cost-control helpers: thinking config, usage/thoughts/grounding logging, daily cap, single-shot POST."""
from __future__ import annotations

from typing import Any
import httpx
from .db import pool

DEFAULT_DAILY_GROUNDING_LIMIT = 40


def thinking_gen_config(
    model: str,
    level: str = "MINIMAL",
    *,
    max_output_tokens: int | None = None,
    json_mode: bool = False,
) -> dict[str, Any]:
    """Build generationConfig that bounds thinking tokens for Gemini 2.5/3/4 models."""
    cfg: dict[str, Any] = {}
    m = (model or "").lower()
    lvl = (level or "MINIMAL").upper()
    if m.startswith(("gemini-3", "gemini-4")):
        cfg["thinkingConfig"] = {"thinkingLevel": lvl}
    elif m.startswith("gemini-2.5"):
        budget = (128 if lvl == "MINIMAL" else 512) if "pro" in m else (0 if lvl == "MINIMAL" else 256)
        cfg["thinkingConfig"] = {"thinkingBudget": budget}
    if max_output_tokens:
        cfg["maxOutputTokens"] = int(max_output_tokens)
    if json_mode:
        cfg["responseMimeType"] = "application/json"
    return cfg


def parse_gemini_usage(data: dict[str, Any]) -> tuple[int, int, int, int]:
    """Return (tokens_in, tokens_out, thoughts_tokens, grounding_queries) from a Gemini response JSON."""
    meta = data.get("usageMetadata") or {}
    tin = int(meta.get("promptTokenCount") or 0)
    tout = int(meta.get("candidatesTokenCount") or 0)
    tth = int(meta.get("thoughtsTokenCount") or 0)
    cand0 = (data.get("candidates") or [{}])[0]
    gm = cand0.get("groundingMetadata") or {}
    gq = len(gm.get("webSearchQueries") or [])
    return tin, tout, tth, gq


def log_gemini_usage(
    task_key: str,
    model: str,
    ok: bool,
    ms: int,
    *,
    tokens_in: int = 0,
    tokens_out: int = 0,
    thoughts_tokens: int = 0,
    grounding_queries: int = 0,
    grounded: bool = False,
    error: str = "",
) -> None:
    """Persist Gemini API telemetry including thinking tokens and grounding search count."""
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO llm_usage_logs
                       (task_key, provider, model, ok, latency_ms, tokens_in, tokens_out,
                        thoughts_tokens, grounding_queries, grounded, error)
                       VALUES (%s, 'gemini', %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (
                        task_key,
                        model,
                        bool(ok),
                        int(ms),
                        int(tokens_in),
                        int(tokens_out),
                        int(thoughts_tokens),
                        int(grounding_queries),
                        bool(grounded),
                        (error or "")[:220],
                    ),
                )
            conn.commit()
    except Exception:
        pass


def get_daily_grounding_limit() -> tuple[bool, int]:
    """Return (enabled, daily_limit) from system_configs."""
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT endpoint_url, status FROM system_configs WHERE sys_key = 'gemini_daily_grounding_limit'"
                )
                row = cur.fetchone()
        if not row:
            return (True, DEFAULT_DAILY_GROUNDING_LIMIT)
        if (row.get("status") or "enabled") == "disabled":
            return (False, 0)
        try:
            limit = max(0, int(row.get("endpoint_url") or DEFAULT_DAILY_GROUNDING_LIMIT))
        except (TypeError, ValueError):
            limit = DEFAULT_DAILY_GROUNDING_LIMIT
        return (True, limit)
    except Exception:
        return (True, DEFAULT_DAILY_GROUNDING_LIMIT)


def check_grounding_budget() -> tuple[bool, int, int]:
    """Return (allowed, used_today, limit) counted on Asia/Shanghai calendar day."""
    enabled, limit = get_daily_grounding_limit()
    if not enabled or limit <= 0:
        return (True, 0, 0)
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT COUNT(*) AS cnt
                       FROM llm_usage_logs
                       WHERE provider = 'gemini'
                         AND (grounded = TRUE OR task_key IN ('discover', 'research', 'target_search'))
                         AND error NOT LIKE '已达今日%%'
                         AND (created_at AT TIME ZONE 'Asia/Shanghai')::date
                             = (NOW() AT TIME ZONE 'Asia/Shanghai')::date"""
                )
                row = cur.fetchone()
                used = int((row or {}).get("cnt") or 0)
        return (used < limit, used, limit)
    except Exception:
        return (True, 0, limit)


async def post_gemini_generate(
    client: httpx.AsyncClient,
    url: str,
    api_key: str,
    body: dict[str, Any],
) -> httpx.Response:
    """Single-shot generateContent POST; only strips thinkingConfig once if rejected with HTTP 400."""
    headers = {"x-goog-api-key": api_key, "content-type": "application/json"}
    resp = await client.post(url, headers=headers, json=body)
    if (
        resp.status_code == 400
        and "thinking" in (resp.text or "").lower()
        and isinstance(body.get("generationConfig"), dict)
        and "thinkingConfig" in body["generationConfig"]
    ):
        gc = dict(body["generationConfig"])
        gc.pop("thinkingConfig", None)
        body2 = {**body, "generationConfig": gc}
        if not gc:
            body2.pop("generationConfig", None)
        resp = await client.post(url, headers=headers, json=body2)
    return resp
