"""Extra channel adapters and credential helpers (Instagram public search, Apollo, Hunter)."""
import os
from typing import Any
from urllib.parse import urlparse
from .crawler import normalize_domain
from .db import pool
from .disc_config import location_text, queries_for

IG_SKIP = {"p", "reel", "reels", "explore", "stories", "tv", "accounts", "directory", "about"}


def cred_key(channel: str, env_name: str = "") -> str:
    """Read stored API key from discovery_credentials with optional environment fallback."""
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT api_key FROM discovery_credentials WHERE channel = %s", (channel,))
            row = cur.fetchone()
    return (row["api_key"] if row else "") or (os.environ.get(env_name, "") if env_name else "")


def apollo_key() -> str:
    return cred_key("apollo", "APOLLO_API_KEY")


def hunter_key() -> str:
    return cred_key("hunter", "HUNTER_API_KEY")


async def run_instagram_web(cfg: dict[str, Any], ctx: Any) -> Any:
    """Discover public Instagram commercial lighting showroom / contractor profiles via Google Search."""
    from .disc_channels import ChannelResult, SOCIAL, _excl_block, _gemini_search, _json_array

    res = ChannelResult(provider="gemini", returned=[])
    for q in queries_for(cfg, "instagram"):
        res.sent.append(q)
        prompt = (
            f"Use Google Search: {q}\nList public Instagram business, showroom, contractor or lighting designer profiles "
            f"(instagram.com/<handle>, NOT /p/, /reel/, /explore/ or /stories/ posts) of NEW commercial lighting companies in {location_text(cfg)}. "
            "Only include profiles appearing in search results. Include their official website if listed in bio or search snippet, otherwise leave empty."
            + _excl_block(ctx) + "\n"
            'Return ONLY a JSON array: [{"name":"","instagram_url":"https://www.instagram.com/...","website":"","summary":""}]'
        )
        text, returned = await _gemini_search(ctx, prompt)
        res.returned = (res.returned or []) + returned
        for it in _json_array(text):
            raw = str(it.get("instagram_url") or "").strip()
            if "instagram.com/" not in raw.lower():
                continue
            path_parts = [p for p in urlparse(raw).path.strip("/").split("/") if p]
            if not path_parts:
                continue
            handle = path_parts[0].lstrip("@")
            if not handle or handle.lower() in IG_SKIP:
                continue
            if any(f"/{seg}/" in raw.lower() for seg in IG_SKIP):
                continue
            site = str(it.get("website") or "").strip()
            res.hits.append({
                "source_kind": "instagram_profile",
                "url": f"https://www.instagram.com/{handle}/",
                "title": str(it.get("name") or handle)[:160],
                "snippet": str(it.get("summary") or "")[:400],
                "claimed_name": str(it.get("name") or "")[:160],
                "claimed_website": site if normalize_domain(site) and not normalize_domain(site).endswith(SOCIAL) else "",
                "query_sent": q,
                "platform_id": handle[:120],
            })
    return res
