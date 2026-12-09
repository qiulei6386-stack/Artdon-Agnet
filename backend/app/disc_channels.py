"""Channel adapters for the lead-search agent.

Every adapter returns raw source hits plus the queries it sent and (when the service reports them) the queries
the service actually ran. Failures are classified so the UI can tell apart: not configured, unauthorized,
quota exhausted, failed, and successful-but-zero-results.
"""
import asyncio
from dataclasses import dataclass, field
import json
import os
import re
import time
from typing import Any
from urllib.parse import urlparse
import httpx
from .crawler import normalize_domain
from .db import pool
from .disc_channels_extra import apollo_key, hunter_key, run_instagram_web
from .disc_config import WEB_SOURCES, location_text, queries_for
from .disc_search_fallback import gemini_in_cooldown, google_maps_places_search, mark_gemini_quota_hit, openai_web_search, pace_gemini
from .gemini_guard import check_grounding_budget, log_gemini_usage, parse_gemini_usage, post_gemini_generate, thinking_gen_config

YT_BASE = "https://www.googleapis.com/youtube/v3"
URL_RE = re.compile(r"https?://[^\s<>\"')]+", re.I)
SOCIAL = ("linkedin.com", "youtube.com", "youtu.be", "facebook.com", "instagram.com", "tiktok.com", "x.com", "twitter.com", "zalo.me")

# 渠道与方式说明：界面上原样展示「实际搜索方式」
METHODS: dict[str, dict[str, Any]] = {
    "web:gemini_google_search": {"channel": "web", "label": "网页检索 · Gemini + Google Search", "provider": "gemini", "needs": "服务端 Gemini API Key（「服务端模型」中配置）"},
    "linkedin:web_search": {"channel": "linkedin", "label": "网页检索 · LinkedIn 企业页", "provider": "gemini", "needs": "同上（通过 Google 搜索公开的 linkedin.com/company 页面，不登录 LinkedIn）"},
    "linkedin:manual_import": {"channel": "linkedin", "label": "人工导入 · LinkedIn 企业页链接", "provider": "manual", "needs": "无（在「导入」中粘贴企业页链接）"},
    "linkedin:official_api": {"channel": "linkedin", "label": "LinkedIn 授权接口", "provider": "linkedin", "needs": "需 LinkedIn 合作伙伴授权（目前未接入）"},
    "youtube:data_api": {"channel": "youtube", "label": "YouTube Data API v3 · 搜索公开视频与频道", "provider": "youtube", "needs": "YouTube Data API Key（Google Cloud 开通，下方填写）"},
    "instagram:web_search": {"channel": "instagram", "label": "网页检索 · Instagram 商业展厅/设计师主页", "provider": "gemini", "needs": "服务端 Gemini API Key（无需 Meta 审核，检索公开 instagram.com 主页并核验官网）"},
    "google_maps:streetview": {"channel": "google_maps", "label": "Google Maps · 街景截图 + 商家展厅实拍", "provider": "google_maps", "needs": "Google Maps API Key（启用 Places API (New) / Street View Static / Maps Static）"},
    "apollo:contacts": {"channel": "contacts", "label": "Apollo.io · 按域名查决策人邮箱与领英", "provider": "apollo", "needs": "Apollo.io API Key（免费/付费账号后台生成，下方填写）"},
    "hunter:domain_search": {"channel": "contacts", "label": "Hunter.io · 按域名批量查商务邮箱", "provider": "hunter", "needs": "Hunter.io API Key（免费/付费账号后台生成，下方填写）"},
}


class ChannelError(Exception):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status  # not_configured / unauthorized / quota / failed


@dataclass
class ChannelResult:
    hits: list[dict[str, Any]] = field(default_factory=list)
    sent: list[str] = field(default_factory=list)
    returned: list[str] | None = None
    quota_used: int = 0
    provider: str = ""


@dataclass
class Ctx:
    transport: httpx.AsyncBaseTransport | None = None  # 本地样例时注入，正式运行为 None
    sample: str = ""
    exclude_domains: tuple[str, ...] = ()
    exclude_names: tuple[str, ...] = ()
    need_new: int = 8
    round_no: int = 1


def _excl_block(ctx: Ctx) -> str:
    if ctx.transport or (not ctx.exclude_domains and not ctx.exclude_names):
        return ""
    doms, nms = ", ".join(ctx.exclude_domains[:70]) or "none", ", ".join(ctx.exclude_names[:50]) or "none"
    return f"\nCRITICAL EXCLUSION LIST — DO NOT return ANY company listed below:\nKnown domains: {doms}\nKnown companies: {nms}"


def _cred(channel: str, env_name: str) -> str:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT api_key FROM discovery_credentials WHERE channel = %s", (channel,))
        row = cur.fetchone()
    return (row["api_key"] if row else "") or os.environ.get(env_name, "")


def gemini_provider() -> dict[str, Any] | None:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT base_url, api_key, default_model FROM llm_providers WHERE provider = 'gemini'")
        return cur.fetchone()


def youtube_key() -> str: return _cred("youtube", "YOUTUBE_API_KEY")
def google_maps_key() -> str: return _cred("google_maps", "GOOGLE_MAPS_API_KEY")


def _classify_google_error(resp: httpx.Response) -> ChannelError:
    try:
        err = resp.json().get("error") or {}
    except Exception:
        err = {}
    reasons = " ".join(str(e.get("reason", "")) for e in err.get("errors") or []) + " " + str(err.get("status", ""))
    msg = str(err.get("message") or f"HTTP {resp.status_code}")[:200]
    if resp.status_code == 429 or re.search(r"quota|dailyLimit|rateLimit|RESOURCE_EXHAUSTED", reasons + msg, re.I):
        return ChannelError("quota", f"配额不足：{msg}")
    if resp.status_code in (401, 403) or re.search(r"keyInvalid|API_KEY_INVALID|PERMISSION_DENIED|accessNotConfigured|forbidden", reasons + msg, re.I):
        return ChannelError("unauthorized", f"授权不足：{msg}")
    return ChannelError("failed", f"服务返回错误：{msg}")


async def _request(client: httpx.AsyncClient, method: str, url: str, **kw: Any) -> httpx.Response:
    """Up to 3 attempts on timeouts / 5xx; quota and auth errors are never retried."""
    last: Exception | None = None
    for attempt in range(3):
        try:
            resp = await client.request(method, url, **kw)
            if resp.status_code >= 500:
                last = ChannelError("failed", f"服务暂时不可用：HTTP {resp.status_code}")
            elif resp.status_code >= 400:
                raise _classify_google_error(resp)
            else:
                return resp
        except ChannelError as exc:
            if exc.status != "failed" or attempt == 2:
                raise
            last = exc
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = ChannelError("failed", f"网络超时或连接失败：{str(exc)[:120]}")
        await asyncio.sleep(0.5 * (attempt + 1))
    raise last or ChannelError("failed", "未知错误")


def _json_array(text: str) -> list[dict[str, Any]]:
    m = re.search(r"\[[\s\S]*\]", text or "")
    if not m:
        return []
    try:
        return [x for x in json.loads(m.group(0)) if isinstance(x, dict)]
    except Exception:
        return []


async def _fallback_openai(prompt: str, prefix: str) -> tuple[str, list[str]]:
    try:
        return await openai_web_search(prompt)
    except Exception as exc:
        raise ChannelError("quota", f"{prefix}（OpenAI 备援：{str(exc)[:85]}）")


async def _gemini_search(ctx: Ctx, prompt: str) -> tuple[str, list[str]]:
    if not ctx.transport:
        allowed, used, limit = check_grounding_budget()
        if not allowed:
            return await _fallback_openai(prompt, f"已达今日 Gemini 联网搜索上限（{used}/{limit} 次）")
        if gemini_in_cooldown():
            return await _fallback_openai(prompt, "配额不足：Gemini 限流冷却中")
    prov = gemini_provider()
    if not ctx.transport and (not prov or not prov.get("api_key") or not prov.get("base_url")):
        raise ChannelError("not_configured", "未配置：服务端 Gemini API Key 为空")
    if not ctx.transport:
        await pace_gemini()
    base = ((prov or {}).get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    model = (prov or {}).get("default_model") or "gemini-3.8-flash"
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "tools": [{"google_search": {}}],
            "generationConfig": thinking_gen_config(model, "LOW", max_output_tokens=2200)}
    t0, ok, err, tin, tout, tth, gq = time.perf_counter(), False, "", 0, 0, 0, 0
    try:
        async with httpx.AsyncClient(timeout=75.0, transport=ctx.transport) as client:
            try:
                resp = await post_gemini_generate(client, f"{base}/models/{model}:generateContent", (prov or {}).get("api_key") or "sample", body)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                raise ChannelError("failed", f"网络超时或连接失败：{str(exc)[:120]}")
            if resp.status_code >= 400:
                raise _classify_google_error(resp)
        data = resp.json()
        tin, tout, tth, gq = parse_gemini_usage(data)
        ok = True
    except ChannelError as exc:
        err = str(exc)
        if not ctx.transport and exc.status in ("quota", "failed"):
            if exc.status == "quota":
                mark_gemini_quota_hit(1800)
            try:
                return await openai_web_search(prompt)
            except Exception:
                pass
        raise
    finally:
        if not ctx.transport:
            log_gemini_usage("discover", model, ok, int((time.perf_counter() - t0) * 1000),
                             tokens_in=tin, tokens_out=tout, thoughts_tokens=tth, grounding_queries=gq, grounded=True, error=err)
    cand = (data.get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts") or [])
    return text, [str(q) for q in (cand.get("groundingMetadata") or {}).get("webSearchQueries") or []]


def _kind_for_url(url: str, default: str) -> str:
    d = normalize_domain(url)
    if d.endswith("linkedin.com"): return "linkedin_company"
    if d.endswith("youtube.com") or d.endswith("youtu.be"):
        return "youtube_video" if "watch" in url or "youtu.be" in d else "youtube_channel"
    return "instagram_profile" if d.endswith("instagram.com") else default


async def run_web(cfg: dict[str, Any], ctx: Ctx) -> ChannelResult:
    res = ChannelResult(provider="gemini", returned=[])
    budget, want, last_err = cfg["per_channel_limit"], max(ctx.need_new + 4, 8), None
    gm_key = "" if ctx.transport else google_maps_key()
    used_maps = used_gem = False
    for source in cfg["channels"]["web"]["sources"]:
        for q in queries_for(cfg, "web", source):
            if len(res.sent) >= budget:
                break
            sq = q
            if not ctx.transport and ctx.round_no >= 2 and ctx.exclude_domains:
                for d in ctx.exclude_domains[:5]:
                    if len(sq) + len(d) + 7 <= 260:
                        sq += f" -site:{d}"
            res.sent.append(sq)
            before = len(res.hits)
            if gm_key:
                try:
                    gm_hits = await google_maps_places_search(q, location_text(cfg), gm_key, limit=want)
                    if gm_hits:
                        res.hits.extend(gm_hits)
                        used_maps = True
                except Exception:
                    pass
            if len(res.hits) - before >= min(want, 6):
                continue
            prompt = (
                f"Use Google Search: {sq}\nFind at least {want} DIFFERENT, REAL, NEW commercial lighting companies located in {location_text(cfg)} "
                f"({WEB_SOURCES[source]} sources). Exclude B2B marketplaces." + _excl_block(ctx) + "\n"
                'Return ONLY a JSON array: [{"name":"","website":"https://...","source_url":"page where you found it",'
                '"source_type":"company_site|trade_show|association|directory","summary":""}]'
            )
            try:
                text, returned = await _gemini_search(ctx, prompt)
                used_gem = True
                res.returned = (res.returned or []) + returned
                for it in _json_array(text):
                    site, src_url = str(it.get("website") or "").strip(), str(it.get("source_url") or it.get("website") or "").strip()
                    if not src_url.startswith("http"):
                        continue
                    st = str(it.get("source_type") or "")
                    res.hits.append({"source_kind": _kind_for_url(src_url, st if st in WEB_SOURCES else source), "url": src_url[:500],
                                     "title": str(it.get("name") or "")[:160], "snippet": str(it.get("summary") or "")[:400],
                                     "claimed_name": str(it.get("name") or "")[:160], "query_sent": q, "platform_id": "",
                                     "claimed_website": site if normalize_domain(site) and not normalize_domain(site).endswith(SOCIAL) else ""})
            except ChannelError as exc:
                last_err = exc
    res.provider = "google_maps+gemini" if (used_maps and used_gem) else ("google_maps" if used_maps else "gemini")
    if not res.hits and last_err is not None:
        raise last_err
    return res


async def run_linkedin_web(cfg: dict[str, Any], ctx: Ctx) -> ChannelResult:
    res = ChannelResult(provider="gemini", returned=[])
    for q in queries_for(cfg, "linkedin"):
        res.sent.append(q)
        prompt = (
            f"Use Google Search: {q}\nList public LinkedIn company pages (linkedin.com/company/...) of NEW commercial lighting companies in {location_text(cfg)}. "
            "Only include pages that appear in search results. If the page shows the company website, include it, otherwise leave it empty." + _excl_block(ctx) + "\n"
            'Return ONLY a JSON array: [{"name":"","linkedin_url":"https://www.linkedin.com/company/...","website":"","summary":""}]'
        )
        text, returned = await _gemini_search(ctx, prompt)
        res.returned = (res.returned or []) + returned
        for it in _json_array(text):
            url = str(it.get("linkedin_url") or "").strip()
            if "linkedin.com/company/" not in url:
                continue
            site = str(it.get("website") or "").strip()
            res.hits.append({
                "source_kind": "linkedin_company", "url": url.split("?")[0][:500], "title": str(it.get("name") or "")[:160],
                "snippet": str(it.get("summary") or "")[:400], "claimed_name": str(it.get("name") or "")[:160],
                "claimed_website": site if normalize_domain(site) and not normalize_domain(site).endswith(SOCIAL) else "",
                "query_sent": q, "platform_id": urlparse(url).path.rstrip("/").split("/")[-1],
            })
    return res


def _site_from_text(text: str) -> str:
    for u in URL_RE.findall(text or ""):
        d = normalize_domain(u)
        if d and not d.endswith(SOCIAL):
            return u.rstrip(".,;")
    return ""


async def run_youtube(cfg: dict[str, Any], ctx: Ctx) -> ChannelResult:
    key = youtube_key() if not ctx.transport else "sample"
    if not key:
        raise ChannelError("not_configured", "未配置：YouTube Data API Key 为空")
    res = ChannelResult(provider="youtube")  # YouTube 不返回实际执行的搜索词：returned 保持 None，界面显示「未返回」
    found: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=30.0, transport=ctx.transport) as client:
        for q in queries_for(cfg, "youtube"):
            res.sent.append(q)
            params = {"part": "snippet", "q": q, "type": "video,channel", "maxResults": 10, "key": key, "relevanceLanguage": cfg["search_lang"]}
            data = (await _request(client, "GET", f"{YT_BASE}/search", params=params)).json()
            res.quota_used += 100
            for it in data.get("items") or []:
                found.append({**it, "_q": q})
        ch_ids = sorted({(it.get("snippet") or {}).get("channelId") or (it.get("id") or {}).get("channelId") for it in found} - {None})
        channels: dict[str, dict[str, Any]] = {}
        if ch_ids:
            data = (await _request(client, "GET", f"{YT_BASE}/channels", params={"part": "snippet", "id": ",".join(ch_ids[:50]), "key": key})).json()
            res.quota_used += 1
            channels = {c["id"]: c for c in data.get("items") or []}
    for it in found:
        sid, sn = it.get("id") or {}, it.get("snippet") or {}
        cid = sn.get("channelId") or sid.get("channelId") or ""
        ch = channels.get(cid) or {}
        site = _site_from_text((ch.get("snippet") or {}).get("description") or "")
        base = {"claimed_website": site, "query_sent": it["_q"], "snippet": (sn.get("description") or "")[:400],
                "extra": {"channel_id": cid, "channel_title": (ch.get("snippet") or {}).get("title") or sn.get("channelTitle") or "",
                          "channel_country_self_declared": (ch.get("snippet") or {}).get("country") or "",
                          "website_from": "频道简介中的链接" if site else ""}}
        if sid.get("kind") == "youtube#video":
            res.hits.append({**base, "source_kind": "youtube_video", "url": f"https://www.youtube.com/watch?v={sid['videoId']}",
                             "platform_id": sid["videoId"], "title": (sn.get("title") or "")[:160], "claimed_name": base["extra"]["channel_title"]})
        elif cid:
            res.hits.append({**base, "source_kind": "youtube_channel", "url": f"https://www.youtube.com/channel/{cid}",
                             "platform_id": cid, "title": (sn.get("title") or "")[:160], "claimed_name": (sn.get("title") or "")[:160]})
    return res


ADAPTERS = {"web:gemini_google_search": run_web, "linkedin:web_search": run_linkedin_web, "instagram:web_search": run_instagram_web, "youtube:data_api": run_youtube}


def plan_methods(cfg: dict[str, Any]) -> list[str]:
    ch, out = cfg["channels"], []
    if ch["web"]["enabled"]: out.append("web:gemini_google_search")
    if ch["linkedin"]["enabled"] and "web_search" in ch["linkedin"]["modes"]: out.append("linkedin:web_search")
    if (ch.get("instagram") or {}).get("enabled"): out.append("instagram:web_search")
    if ch["youtube"]["enabled"]: out.append("youtube:data_api")
    return out


def availability() -> dict[str, dict[str, str]]:
    """Static configuration state per method (the latest run result is added by the route)."""
    prov = gemini_provider()
    gem = "ok" if prov and prov.get("api_key") else "not_configured"
    return {
        "web:gemini_google_search": {"state": gem},
        "linkedin:web_search": {"state": gem},
        "linkedin:manual_import": {"state": "ok"},
        "linkedin:official_api": {"state": "not_connected"},
        "instagram:web_search": {"state": gem},
        "youtube:data_api": {"state": "ok" if youtube_key() else "not_configured"},
        "google_maps:streetview": {"state": "ok" if google_maps_key() else "not_configured"},
        "apollo:contacts": {"state": "ok" if apollo_key() else "not_configured"},
        "hunter:domain_search": {"state": "ok" if hunter_key() else "not_configured"},
    }
