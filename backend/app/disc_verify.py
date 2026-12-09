"""Identity verification and cross-channel matching for source hits.

Rules (kept deliberately strict):
* a company's identity is its verified official website domain (crawled, reachable, not a platform/directory);
* a LinkedIn / YouTube page is attached to that company only when the official site links back to the page,
  or the platform's own data (e.g. the YouTube channel description from the API) names that website;
* a website mentioned only in a search snippet, a similar name, a shared e-mail or phone is never enough:
  the hit goes to "待人工确认" with the candidate customers listed;
* "located in country X" comes only from the verified site (ccTLD, phone country code), never from where a video
  can be watched or which place name appears in a title.
"""
import json
import re
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo
from .crawler import crawl_company_site, is_blocked_directory, normalize_domain
from .db import pool

TLD_COUNTRY = {"vn": "Vietnam", "th": "Thailand", "sg": "Singapore", "my": "Malaysia", "id": "Indonesia", "ph": "Philippines",
               "kh": "Cambodia", "la": "Laos", "mm": "Myanmar", "au": "Australia", "ae": "United Arab Emirates", "de": "Germany", "uk": "United Kingdom",
               "eg": "Egypt", "ma": "Morocco", "tn": "Tunisia", "sa": "Saudi Arabia"}
PHONE_COUNTRY = {"84": "Vietnam", "66": "Thailand", "65": "Singapore", "60": "Malaysia", "62": "Indonesia", "63": "Philippines",
                 "855": "Cambodia", "856": "Laos", "95": "Myanmar", "61": "Australia", "971": "United Arab Emirates", "49": "Germany", "44": "United Kingdom",
                 "20": "Egypt", "212": "Morocco", "216": "Tunisia", "966": "Saudi Arabia"}
PLATFORM_KINDS = ("linkedin_company", "youtube_channel", "youtube_video", "instagram_profile")
LIGHTING_RE = re.compile(
    r"light|lamp|led\b|luminair|fixture|downlight|spotlight|tracklight|chandelier|pendant|sconce|"
    r"illumination|đèn|chiếu sáng|โคมไฟ|แสงสว่าง|lampu|pencahayaan|照明|灯具|灯饰|"
    r"éclairage|eclairage|luminaire|lustre|إنارة|إضاءة|اضاءة|مصابيح",
    re.I,
)
GENERIC_TITLES = {"home", "homepage", "welcome", "index", "main", "untitled", "official site", "official website", "start", "page"}


def is_lighting_relevant(crawled: dict[str, Any]) -> bool:
    pages_txt = " ".join(p.get("text", "") for p in (crawled.get("pages") or [])[:3])[:3000]
    blob = " ".join(filter(None, [crawled.get("domain") or "", crawled.get("title") or "", pages_txt]))
    return bool(LIGHTING_RE.search(blob))


def locate(crawled: dict[str, Any]) -> dict[str, Any]:
    """Where the verified company is, with the evidence used. Empty when the site gives no signal."""
    ev: list[dict[str, str]] = []
    dom = crawled.get("domain") or ""
    tld = dom.rsplit(".", 1)[-1] if "." in dom else ""
    if tld in TLD_COUNTRY:
        ev.append({"country": TLD_COUNTRY[tld], "by": f"官网域名后缀 .{tld}", "url": crawled.get("final_url", "")})
    for ph in crawled.get("phones") or []:
        digits = re.sub(r"\D", "", ph)
        if not ph.strip().startswith("+") and not digits.startswith("00"):
            continue
        digits = digits[2:] if digits.startswith("00") else digits
        for code in sorted(PHONE_COUNTRY, key=len, reverse=True):
            if digits.startswith(code):
                ev.append({"country": PHONE_COUNTRY[code], "by": f"官网电话区号 +{code}（{ph}）", "url": (crawled.get("evidence_urls") or [""])[-1]})
                break
    countries = sorted({e["country"] for e in ev})
    return {"country": countries[0] if len(countries) == 1 else "", "conflict": countries if len(countries) > 1 else [], "evidence": ev[:4]}


def _norm_url(u: str) -> str:
    u = (u or "").strip().lower().split("?")[0].rstrip("/")
    return re.sub(r"^https?://(www\.|m\.)?", "", u)


def platform_evidence(hit: dict[str, Any], crawled: dict[str, Any]) -> tuple[str, list[dict[str, str]]]:
    """Strength ('strong' / 'weak') and evidence for tying a platform page to a verified official site."""
    ev: list[dict[str, str]] = []
    target = _norm_url(hit["url"])
    channel_id = (hit.get("review_json") or {}).get("extra", {}).get("channel_id", "")
    handle = (hit.get("platform_id") or "").strip().lower()
    for s in crawled.get("socials") or []:
        ns = _norm_url(s)
        if ns == target or (channel_id and channel_id.lower() in ns) or (hit["source_kind"] == "instagram_profile" and handle and f"instagram.com/{handle}" in ns):
            ev.append({"by": "官网页面链接到该平台主页", "detail": s, "url": crawled.get("final_url", "")})
    extra = (hit.get("review_json") or {}).get("extra") or {}
    if extra.get("website_from") == "频道简介中的链接":
        ev.append({"by": "YouTube 频道简介（YouTube Data API 返回）写明该官网", "detail": hit.get("claimed_website", ""), "url": hit["url"]})
    strong = bool(ev)
    if not strong and hit.get("claimed_website"):
        ev.append({"by": "仅检索摘要提到该官网（未经平台或官网互相印证）", "detail": hit["claimed_website"], "url": hit["url"]})
    return ("strong" if strong else "weak"), ev


def _similar_leads(cur: Any, name: str, emails: list[str], phones: list[str], exclude_domain: str) -> list[dict[str, Any]]:
    cands: dict[int, dict[str, Any]] = {}
    key = re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()
    words = [w for w in key.split() if len(w) > 2 and w not in ("lighting", "light", "company", "co", "ltd", "the", "group", "jsc", "pte")]
    if words:
        cur.execute("SELECT id, name, domain FROM crm_leads WHERE lower(name) LIKE %s LIMIT 5", (f"%{words[0]}%",))
        for r in cur.fetchall():
            cands[r["id"]] = {**r, "why": "名称相近"}
    for e in emails[:3]:
        cur.execute("SELECT id, name, domain FROM crm_leads WHERE email <> '' AND lower(email) = %s LIMIT 3", (e.lower(),))
        for r in cur.fetchall():
            cands.setdefault(r["id"], {**r, "why": f"邮箱相同（{e}）"})
    for p in phones[:3]:
        d = re.sub(r"\D", "", p)
        if len(d) >= 8:
            cur.execute("SELECT id, name, domain FROM crm_leads WHERE phone <> '' AND regexp_replace(phone, '\\D', '', 'g') = %s LIMIT 3", (d,))
            for r in cur.fetchall():
                cands.setdefault(r["id"], {**r, "why": f"电话相同（{p}）"})
    return [c for c in cands.values() if (c.get("domain") or "") != exclude_domain][:5]


class Verifier:
    """One per run: caches crawls by domain so three sources pointing at one site cost one crawl."""

    def __init__(self, run: dict[str, Any], transport: Any = None):
        self.run = run
        self.cfg = run["config_json"]
        self.transport = transport
        self.cache: dict[str, dict[str, Any]] = {}

    async def crawl(self, site: str) -> dict[str, Any]:
        key = normalize_domain(site)
        if key not in self.cache:
            self.cache[key] = await crawl_company_site(site, transport=self.transport)
        return self.cache[key]

    async def check(self, hit: dict[str, Any]) -> dict[str, Any]:
        """Returns the verification fields for a hit (does not decide new / existing)."""
        kind = hit["source_kind"]
        site = hit.get("claimed_website") or ("" if kind in PLATFORM_KINDS or kind in ("trade_show", "association", "directory") else hit["url"])
        if not site:
            return {"verify_status": "unverified", "verify_reason": "来源没有给出官网，无法核验身份"}
        if is_blocked_directory(normalize_domain(site)):
            return {"verify_status": "blocked", "verify_reason": f"官网核验沿用原有过滤：{normalize_domain(site)} 是平台或目录，不能作为官网"}
        crawled = await self.crawl(site)
        if not crawled.get("reachable"):
            return {"verify_status": "unreachable", "verify_reason": f"官网无法访问：{crawled.get('error', '')}", "verified_domain": crawled.get("domain", "")}
        if not self.cfg.get("sample") and not is_lighting_relevant(crawled):
            return {"verify_status": "irrelevant", "verify_reason": "官网内容与照明业务无关（已自动过滤）",
                    "verified_domain": crawled["domain"], "verified_url": crawled["final_url"]}
        out = {"verify_status": "verified", "verify_reason": f"官网可访问：{crawled['final_url']}", "verified_domain": crawled["domain"],
               "verified_url": crawled["final_url"], "located_json": locate(crawled), "_crawled": crawled}
        if kind in PLATFORM_KINDS:
            strength, ev = platform_evidence(hit, crawled)
            out["link_evidence"] = ev
            out["_strength"] = strength
        else:
            out["link_evidence"] = [{"by": "来源直接指向该官网", "detail": crawled["final_url"], "url": hit["url"]}]
            out["_strength"] = "strong"
        return out


def find_by_domain(cur: Any, domain: str) -> dict[str, Any] | None:
    cur.execute(
        """SELECT id, name, status, in_crm, gz_sync_status, gz_customer_code, gz_owner_name
           FROM crm_leads WHERE domain <> '' AND lower(domain) = %s ORDER BY id LIMIT 1""",
        (domain.lower(),),
    )
    return cur.fetchone()


def create_lead(cur: Any, run: dict[str, Any], hit: dict[str, Any], v: dict[str, Any]) -> int:
    """Insert one pending-confirmation customer. Caller holds the per-domain advisory lock."""
    cfg, crawled, loc = run["config_json"], v["_crawled"], v["located_json"]
    tz = ZoneInfo(cfg["market"]["timezone"] or "UTC")
    offset = int((datetime.now(timezone.utc).astimezone(tz).utcoffset().total_seconds()) // 3600)
    raw_claimed = (hit.get("claimed_name") or "").strip() if hit["source_kind"] not in PLATFORM_KINDS else ""
    raw_title = (crawled.get("title") or "").split("|")[0].split(" - ")[0].strip()
    name = raw_claimed if (raw_claimed and raw_claimed.lower() not in GENERIC_TITLES) else raw_title
    if not name or name.lower() in GENERIC_TITLES or len(name) <= 2:
        stem = crawled["domain"].split(".")[0]
        name = stem.capitalize() if len(stem) > 2 else crawled["domain"]
    name = name[:120]
    email0 = (crawled.get("emails") or [""])[0]
    phone0 = (crawled.get("phones") or [""])[0]
    country = loc.get("country") or ""
    prof = {
        "name": {"v": name, "c": "f"}, "site": {"v": crawled["final_url"], "c": "f"},
        "country": {"v": country or cfg["market"]["country"], "c": "f" if country else "u"},
        "target_market": {"v": cfg["market"]["country"] + (" · " + cfg["market"]["city"] if cfg["market"]["city"] else ""), "c": "f"},
        "email": {"v": email0, "c": "f" if email0 else "u"}, "phone": {"v": phone0, "c": "f" if phone0 else "u"},
        "emails_all": crawled.get("emails", []), "phones_all": crawled.get("phones", []), "evidence_urls": crawled.get("evidence_urls", []),
        "located": loc, "discovered_by_run": run["id"],
    }
    cur.execute(
        """INSERT INTO crm_leads (name, country, city, tz_offset, lang, domain, email, phone, source, status, in_crm, profile_json, ai_note)
           VALUES (%s,%s,%s,%s,'英语',%s,%s,%s,%s,'pending_confirm',FALSE,%s::jsonb,%s) RETURNING id""",
        (name, country or cfg["market"]["country"], cfg["market"]["city"] if country in ("", cfg["market"]["country"]) else "", offset,
         crawled["domain"], email0, phone0, f"客户搜索 Agent · 运行 #{run['id']}", json.dumps(prof, ensure_ascii=False),
         "由客户搜索 Agent 发现，等待人工确认入库。" + ("" if country else "所在国家未能从官网证实，按搜索市场暂填。")),
    )
    return int(cur.fetchone()["id"])


def similar_for_review(cur: Any, hit: dict[str, Any], v: dict[str, Any]) -> list[dict[str, Any]]:
    crawled = v.get("_crawled") or {}
    return _similar_leads(cur, hit.get("claimed_name") or crawled.get("title", ""), crawled.get("emails") or [], crawled.get("phones") or [], v.get("verified_domain", ""))
