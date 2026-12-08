"""Pacing, Gemini quota cooldown, OpenAI Responses web_search, and Google Maps Places fallback."""
from __future__ import annotations

import asyncio
import time
from typing import Any
import httpx
from .crawler import is_blocked_directory, normalize_domain
from .db import pool

MIN_GEM_GAP = 2.5
_GEM_LOCK = asyncio.Lock()
_LAST_GEM_TS = 0.0
_GEM_COOLDOWN_UNTIL = 0.0


def gemini_in_cooldown() -> bool:
    return time.monotonic() < _GEM_COOLDOWN_UNTIL


def mark_gemini_quota_hit(seconds: int = 1800) -> None:
    global _GEM_COOLDOWN_UNTIL
    until = time.monotonic() + max(60, int(seconds))
    if until > _GEM_COOLDOWN_UNTIL:
        _GEM_COOLDOWN_UNTIL = until


async def pace_gemini() -> None:
    global _LAST_GEM_TS
    async with _GEM_LOCK:
        now = time.monotonic()
        wait = MIN_GEM_GAP - (now - _LAST_GEM_TS)
        if wait > 0:
            await asyncio.sleep(wait)
        _LAST_GEM_TS = time.monotonic()


def _log_usage(task: str, provider: str, model: str, ok: bool, ms: int, err: str) -> None:
    try:
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO llm_usage_logs (task_key, provider, model, ok, latency_ms, error) VALUES (%s,%s,%s,%s,%s,%s)",
                (task, provider, model, ok, ms, err[:220]),
            )
            conn.commit()
    except Exception:
        pass


def openai_provider() -> dict[str, Any] | None:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT base_url, api_key, default_model FROM llm_providers WHERE provider = 'openai'")
        return cur.fetchone()


async def openai_web_search(prompt: str, *, task: str = "discover") -> tuple[str, list[str]]:
    prov = openai_provider()
    key = ((prov or {}).get("api_key") or "").strip()
    base = ((prov or {}).get("base_url") or "https://api.openai.com/v1").rstrip("/")
    model = ((prov or {}).get("default_model") or "gpt-6.2-sol").strip()
    if not key or not base:
        raise RuntimeError("OpenAI 未配置 API Key")
    body = {
        "model": model,
        "tools": [{"type": "web_search"}],
        "tool_choice": "auto",
        "include": ["web_search_call.action.sources"],
        "input": prompt,
    }
    t0 = time.perf_counter()
    ok, err = False, ""
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                f"{base}/responses",
                headers={"authorization": f"Bearer {key}", "content-type": "application/json"},
                json=body,
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"OpenAI HTTP {resp.status_code}: {resp.text[:160]}")
        data = resp.json()
        text, queries = "", []
        for item in data.get("output") or []:
            if item.get("type") == "web_search_call":
                act = item.get("action") or {}
                queries += [str(x) for x in ([act.get("query")] + list(act.get("queries") or [])) if x]
            elif item.get("type") == "message":
                for part in item.get("content") or []:
                    if part.get("type") == "output_text":
                        text += str(part.get("text") or "")
        ok = True
        return text, queries
    except Exception as exc:
        err = str(exc)
        raise
    finally:
        _log_usage(task, "openai", model, ok, int((time.perf_counter() - t0) * 1000), err)


async def google_maps_places_search(
    query: str, location: str, api_key: str, *, limit: int = 12,
) -> list[dict[str, Any]]:
    if not api_key:
        return []
    headers = {
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "places.displayName,places.websiteUri,places.formattedAddress,places.internationalPhoneNumber,places.primaryTypeDisplayName",
        "Content-Type": "application/json",
    }
    body = {"textQuery": f"{query} in {location}".strip(), "maxResultCount": max(1, min(20, int(limit)))}
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post("https://places.googleapis.com/v1/places:searchText", headers=headers, json=body)
    if resp.status_code >= 400:
        raise RuntimeError(f"Places API HTTP {resp.status_code}: {resp.text[:160]}")
    hits: list[dict[str, Any]] = []
    for p in (resp.json().get("places") or []):
        site = str(p.get("websiteUri") or "").strip()
        dom = normalize_domain(site)
        if not dom or is_blocked_directory(dom):
            continue
        name = str(((p.get("displayName") or {}).get("text")) or "").strip()[:160]
        addr = str(p.get("formattedAddress") or "").strip()
        ptype = str(((p.get("primaryTypeDisplayName") or {}).get("text")) or "").strip()
        phone = str(p.get("internationalPhoneNumber") or "").strip()
        snip = " · ".join(x for x in (ptype, addr, phone) if x)[:400]
        hits.append({
            "source_kind": "company_site",
            "url": site[:500],
            "title": name or dom,
            "snippet": snip,
            "claimed_name": name or dom,
            "claimed_website": site[:500],
            "query_sent": query,
            "platform_id": "",
        })
    return hits
