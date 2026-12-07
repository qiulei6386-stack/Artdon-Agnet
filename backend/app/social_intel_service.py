"""Multi-channel social intelligence & decision-maker enrichment (Apollo, Hunter, YouTube, LinkedIn, Instagram)."""
import asyncio
from datetime import datetime, timezone
import json
import re
from typing import Any
from urllib.parse import urlparse
import httpx
from .crawler import normalize_domain
from .db import pool
from .disc_channels import youtube_key
from .disc_channels_extra import apollo_key, hunter_key
from .dossier_pdf import generate_lead_dossier_pdf
from .events import emit_event
from .free_intel_service import fetch_free_deep_intel, merge_free_intel

GENERIC_WORDS = {"lighting", "light", "lights", "led", "company", "group", "ltd", "pte", "sdn", "bhd", "jsc", "corp", "inc", "commercial", "trading", "service", "solutions", "engineering"}
IG_SKIP = {"p", "reel", "reels", "explore", "stories", "tv", "accounts", "directory", "about"}
EXEC_RE = re.compile(r"ceo|founder|owner|director|manager|head|president|vp|procure|purchas|buyer|project|sales", re.I)
GENERIC_EMAIL_RE = re.compile(r"^(info|sales|contact|hello|support|admin|office|marketing|enquiry|inquiry|service|mail|hr|jobs|careers)@", re.I)


def _clean_ig(url: str) -> str:
    raw = (url or "").strip()
    if "instagram.com/" not in raw.lower():
        return ""
    parts = [p for p in urlparse(raw).path.strip("/").split("/") if p]
    if not parts or any(f"/{s}/" in raw.lower() for s in IG_SKIP):
        return ""
    handle = parts[0].lstrip("@")
    return "" if (not handle or handle.lower() in IG_SKIP) else f"https://www.instagram.com/{handle}/"


def _tokens(name: str, domain: str) -> list[str]:
    stem = (domain or "").split(".")[0].lower()
    raw = re.findall(r"[a-z0-9]{3,}", (name or "").lower())
    out = [w for w in raw if w not in GENERIC_WORDS]
    if len(stem) >= 3 and stem not in GENERIC_WORDS and stem not in out:
        out.insert(0, stem)
    return out[:6]


async def _fetch_apollo(domain: str) -> dict[str, Any]:
    key = apollo_key()
    if not key:
        return {"status": "no_key"}
    if not domain:
        return {"status": "no_domain"}
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post("https://api.apollo.io/api/v1/organizations/enrich",
                                  headers={"x-api-key": key, "Content-Type": "application/json"}, json={"domain": domain})
        if r.status_code != 200:
            return {"status": "error", "code": r.status_code}
        org = (r.json() or {}).get("organization") or {}
        if not org.get("name") and not org.get("linkedin_url"):
            return {"status": "no_match"}
        ph = (org.get("primary_phone") or {}).get("number") or org.get("phone") or ""
        return {
            "status": "ok",
            "name": str(org.get("name") or "")[:120],
            "linkedin_url": str(org.get("linkedin_url") or "")[:240],
            "facebook_url": str(org.get("facebook_url") or "")[:240],
            "twitter_url": str(org.get("twitter_url") or "")[:240],
            "founded_year": str(org.get("founded_year") or "")[:16],
            "employees": org.get("estimated_num_employees"),
            "industry": str(org.get("industry") or "")[:80],
            "description": str(org.get("short_description") or "")[:260],
            "phone": str(ph)[:60],
            "address": str(org.get("raw_address") or "")[:180],
            "keywords": [str(x) for x in (org.get("keywords") or [])[:6]],
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:120]}


async def _fetch_hunter(domain: str, enabled: bool, existing_hunter: dict[str, Any] | None = None) -> dict[str, Any]:
    if existing_hunter and existing_hunter.get("status") == "ok":
        return {**existing_hunter, "cached": True}
    key = hunter_key()
    if not key:
        return {"status": "no_key", "contacts": []}
    if not enabled:
        return {"status": "skipped_low_score", "contacts": [], "note": "初筛未达 85 分，默认保留免费额度（可手动点补查）"}
    if not domain:
        return {"status": "no_domain", "contacts": []}
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.get("https://api.hunter.io/v2/domain-search", params={"domain": domain, "type": "personal", "limit": 3, "api_key": key})
        if r.status_code != 200:
            return {"status": "error", "code": r.status_code, "contacts": []}
        body = r.json() or {}
        data = body.get("data") or {}
        contacts = []
        for e in data.get("emails") or []:
            nm = " ".join(x for x in (e.get("first_name"), e.get("last_name")) if x).strip()
            contacts.append({
                "name": nm[:80],
                "position": str(e.get("position") or "")[:80],
                "seniority": str(e.get("seniority") or "")[:30],
                "department": str(e.get("department") or "")[:40],
                "email": str(e.get("value") or "").lower()[:120],
                "confidence": int(e.get("confidence") or 0),
                "linkedin": str(e.get("linkedin") or "")[:240],
                "phone": str(e.get("phone_number") or "")[:60],
                "type": str(e.get("type") or "")[:20],
            })
        contacts.sort(key=lambda c: (0 if c["type"] == "personal" else 1, 0 if EXEC_RE.search(c["position"] or c["seniority"]) else 1, -c["confidence"]))
        socials = {}
        for k in ("linkedin", "instagram", "youtube", "facebook", "twitter"):
            v = str(data.get(k) or "").strip()
            if v and not v.startswith("http"):
                v = f"https://{k}.com/{v.lstrip('@')}"
            if v:
                socials[k] = v[:240]
        return {
            "status": "ok",
            "pattern": str(data.get("pattern") or "")[:60],
            "organization": str(data.get("organization") or "")[:120],
            "total": int((body.get("meta") or {}).get("results") or len(contacts)),
            "socials": socials,
            "contacts": contacts[:8],
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:120], "contacts": []}


async def _fetch_youtube(name: str, domain: str, country: str) -> dict[str, Any]:
    key = youtube_key()
    if not key:
        return {"status": "no_key", "channels": [], "videos": []}
    toks = _tokens(name, domain)
    if not toks:
        return {"status": "no_match", "channels": [], "videos": []}
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.get("https://www.googleapis.com/youtube/v3/search",
                                 params={"part": "snippet", "q": f"{name} {country} lighting", "type": "channel,video", "maxResults": 5, "key": key})
        if r.status_code != 200:
            return {"status": "error", "code": r.status_code, "channels": [], "videos": []}
        channels, videos = [], []
        for it in (r.json() or {}).get("items") or []:
            sid, sn = it.get("id") or {}, it.get("snippet") or {}
            blob = " ".join([sn.get("channelTitle") or "", sn.get("title") or "", sn.get("description") or ""]).lower()
            if not any(t in blob for t in toks):
                continue
            cid, vid = sid.get("channelId") or sn.get("channelId") or "", sid.get("videoId") or ""
            if sid.get("kind") == "youtube#channel" and cid and len(channels) < 2:
                channels.append({"title": str(sn.get("title") or "")[:100], "url": f"https://www.youtube.com/channel/{cid}"})
            elif sid.get("kind") == "youtube#video" and vid and len(videos) < 3:
                videos.append({"title": str(sn.get("title") or "")[:110], "channel": str(sn.get("channelTitle") or "")[:70],
                               "url": f"https://www.youtube.com/watch?v={vid}", "published_at": str(sn.get("publishedAt") or "")[:10]})
        return {"status": "ok", "channels": channels, "videos": videos}
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:120], "channels": [], "videos": []}


def _existing_hit_socials(lead_id: int) -> dict[str, str]:
    out: dict[str, str] = {}
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT source_kind, url FROM discovery_hits WHERE lead_id=%s ORDER BY id DESC LIMIT 20", (lead_id,))
            rows = cur.fetchall()
    for r in rows:
        sk, u = r.get("source_kind"), (r.get("url") or "").strip()
        if sk == "linkedin_company" and "linkedin.com/company/" in u and "linkedin" not in out:
            out["linkedin"] = u.split("?")[0][:240]
        elif sk == "instagram_profile" and "instagram" not in out:
            ig = _clean_ig(u)
            if ig:
                out["instagram"] = ig
        elif sk == "youtube_channel" and "youtube" not in out:
            out["youtube"] = u[:240]
    return out


async def _fetch_gemini_socials(name: str, domain: str, country: str, missing: list[str]) -> dict[str, str]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT base_url, api_key, default_model FROM llm_providers WHERE provider='gemini'")
            prov = cur.fetchone()
    if not prov or not prov.get("api_key") or not prov.get("base_url") or not missing:
        return {}
    base = prov["base_url"].rstrip("/")
    model = prov.get("default_model") or "gemini-2.5-flash"
    prompt = (
        f"Use Google Search to find official {', '.join(missing)} profile URLs ONLY for company '{name}' "
        f"(website: {domain}, country: {country}). Never guess or fabricate URLs; leave empty if not confirmed in search results.\n"
        'Return ONLY JSON: {"linkedin_url":"","instagram_url":""}'
    )
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(f"{base}/models/{model}:generateContent",
                                  headers={"x-goog-api-key": prov["api_key"], "content-type": "application/json"},
                                  json={"contents": [{"role": "user", "parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]})
        if r.status_code != 200:
            return {}
        cand = ((r.json() or {}).get("candidates") or [{}])[0]
        txt = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts") or [])
        m = re.search(r"\{[\s\S]*\}", txt)
        obj = json.loads(m.group(0)) if m else {}
        out: dict[str, str] = {}
        li = str(obj.get("linkedin_url") or "").strip()
        if "linkedin.com/company/" in li.lower():
            out["linkedin"] = li.split("?")[0][:240]
        ig = _clean_ig(str(obj.get("instagram_url") or ""))
        if ig:
            out["instagram"] = ig
        return out
    except Exception:
        return {}


async def fetch_lead_social_intel(lead: dict[str, Any], crawled_socials: list[dict[str, str]] | None = None, *,
                                  include_hunter: bool = True, existing_hunter: dict[str, Any] | None = None) -> dict[str, Any]:
    dom = normalize_domain(lead.get("domain") or (lead.get("profile_json") or {}).get("site", {}).get("v") or "")
    name, ctry = lead.get("name") or dom, lead.get("country") or ""
    ap, hn, yt = await asyncio.gather(_fetch_apollo(dom), _fetch_hunter(dom, include_hunter, existing_hunter), _fetch_youtube(name, dom, ctry))
    profs: dict[str, str] = {}
    for s in crawled_socials or []:
        u = str(s.get("url") or "") if isinstance(s, dict) else str(s or "")
        pl = (s.get("platform") if isinstance(s, dict) else "") or ""
        lu = u.lower()
        if ("linkedin.com" in lu or "linkedin" in pl.lower()) and "linkedin" not in profs:
            profs["linkedin"] = u.split("?")[0][:240]
        elif ("instagram.com" in lu or "instagram" in pl.lower()) and "instagram" not in profs:
            ig = _clean_ig(u)
            if ig:
                profs["instagram"] = ig
        elif ("youtube.com" in lu or "youtu.be" in lu or "youtube" in pl.lower()) and "youtube" not in profs:
            profs["youtube"] = u[:240]
        elif "facebook.com" in lu and "facebook" not in profs:
            profs["facebook"] = u[:240]
    for k, v in _existing_hit_socials(int(lead["id"])).items():
        profs.setdefault(k, v)
    if ap.get("linkedin_url"):
        profs.setdefault("linkedin", ap["linkedin_url"])
    if ap.get("facebook_url"):
        profs.setdefault("facebook", ap["facebook_url"])
    if ap.get("twitter_url"):
        profs.setdefault("twitter", ap["twitter_url"])
    for k, v in (hn.get("socials") or {}).items():
        profs.setdefault(k, v)
    if yt.get("channels"):
        profs.setdefault("youtube", yt["channels"][0]["url"])
    miss = [k for k in ("linkedin", "instagram") if k not in profs]
    if miss:
        for k, v in (await _fetch_gemini_socials(name, dom, ctry, miss)).items():
            profs.setdefault(k, v)
    return {"fetched_at": datetime.now(timezone.utc).isoformat(), "apollo": ap, "hunter": hn, "youtube": yt, "profiles": profs}


def merge_social_intel(research: dict[str, Any], intel: dict[str, Any]) -> None:
    research["social_intel"] = intel
    cv = research.setdefault("contacts_verified", {})
    cp = research.setdefault("company_profile", {})
    ap = intel.get("apollo") or {}
    hn = intel.get("hunter") or {}
    profs = intel.get("profiles") or {}

    socials = list(cv.get("socials") or [])
    seen = {str(s.get("url") or "").lower().rstrip("/") for s in socials if isinstance(s, dict)}
    lbls = {"linkedin": "LinkedIn", "instagram": "Instagram", "youtube": "YouTube", "facebook": "Facebook", "twitter": "X/Twitter"}
    for k in ("linkedin", "instagram", "youtube", "facebook", "twitter"):
        u = profs.get(k)
        if u and u.lower().rstrip("/") not in seen:
            seen.add(u.lower().rstrip("/"))
            socials.append({"platform": lbls[k], "url": u})
    cv["socials"] = socials[:10]

    h_emails = [c["email"] for c in (hn.get("contacts") or []) if c.get("email") and c.get("confidence", 0) >= 60]
    cur_emails = [str(x).lower() for x in (cv.get("emails") or []) if x]
    cv["emails"] = list(dict.fromkeys(h_emails + cur_emails))[:8]
    if ap.get("phone") and not cv.get("phones"):
        cv["phones"] = [ap["phone"]]

    dm_cur = str(cp.get("decision_makers") or "").strip()
    if (not dm_cur or dm_cur in ("未查到", "未查到（待核实）", "Not found")) and hn.get("contacts"):
        named = [c for c in hn["contacts"] if c.get("name")]
        src = named or hn["contacts"]
        bits = [f"{c['name'] or '商务联系'} ({c['position'] or c['department'] or '联系邮箱'} · {c['email']})" for c in src[:3]]
        if bits:
            cp["decision_makers"] = "；".join(bits)[:260]
    if not cp.get("founded_year") and ap.get("founded_year"):
        cp["founded_year"] = ap["founded_year"]
    if not cp.get("scale_and_showrooms") and ap.get("employees"):
        cp["scale_and_showrooms"] = f"Apollo 估算员工约 {ap['employees']} 人" + (f"（{ap['industry']}）" if ap.get("industry") else "")


def pick_best_email_and_contact(lead: dict[str, Any], research: dict[str, Any], intel: dict[str, Any]) -> tuple[str, str]:
    """Prefer high-confidence personal decision-maker email over generic info@/sales@, and return clean person name."""
    cv = research.get("contacts_verified") or {}
    h_cts = (intel.get("hunter") or {}).get("contacts") or []
    best_dm = next((c for c in h_cts if c.get("email") and c.get("type") == "personal" and int(c.get("confidence") or 0) >= 70), None)
    cur_email = (lead.get("email") or "").strip().lower()
    if best_dm and (not cur_email or GENERIC_EMAIL_RE.match(cur_email)):
        new_email = best_dm["email"].lower()
    else:
        new_email = cur_email or ((cv.get("emails") or [""])[0])
    named = [c for c in h_cts if (c.get("name") or "").strip()]
    new_contact = (lead.get("contact") or "").strip() or (named[0]["name"].strip()[:80] if named else "")
    return new_email, new_contact


async def refresh_lead_social_intel(lead_id: int) -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id=%s", (lead_id,))
            lead = cur.fetchone()
    if not lead:
        raise ValueError("Lead not found")
    research = dict(lead.get("research_json") or {})
    crawled_soc = ((research.get("contacts_verified") or {}).get("socials")) or []
    old_hunter = (research.get("social_intel") or {}).get("hunter")
    intel, free_intel = await asyncio.gather(
        fetch_lead_social_intel(lead, crawled_soc, include_hunter=True, existing_hunter=old_hunter),
        fetch_free_deep_intel(lead),
    )
    merge_social_intel(research, intel)
    merge_free_intel(research, free_intel)
    pdf_path = generate_lead_dossier_pdf(lead, research) if research.get("executive_summary") else (lead.get("dossier_pdf_path") or "")

    new_email, new_contact = pick_best_email_and_contact(lead, research, intel)
    prof = dict(lead.get("profile_json") or {})
    if new_email:
        prof["email"] = {"v": new_email, "c": "f"}
    if new_contact:
        prof["contact"] = {"v": new_contact, "c": "f"}
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE crm_leads SET research_json=%s::jsonb, dossier_pdf_path=%s, email=%s, contact=%s,
                          profile_json=%s::jsonb, updated_at=NOW() WHERE id=%s""",
                (json.dumps(research, ensure_ascii=False), pdf_path, new_email, new_contact, json.dumps(prof, ensure_ascii=False), lead_id),
            )
        conn.commit()
    n_c = len((intel.get("hunter") or {}).get("contacts") or [])
    n_p = len(intel.get("profiles") or {})
    await emit_event("lead", "research", lead_id, "done", f"已补查多渠道档案（社媒 {n_p} 个 / 决策人邮箱 {n_c} 条）并更新背调 PDF")
    return {"ok": True, "social_intel": intel, "free_intel": free_intel, "has_pdf": bool(pdf_path)}
