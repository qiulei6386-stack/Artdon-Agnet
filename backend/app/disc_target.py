"""Targeted company search by Country + Company Name (+ optional City/Website) with CRM dedup and deep research."""
import asyncio
import json
import re
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
import httpx
from .crawler import crawl_company_site, is_blocked_directory, normalize_domain
from .db import pool
from .events import emit_event
from .gemini_guard import (
    check_grounding_budget, log_gemini_usage, parse_gemini_usage, post_gemini_generate, thinking_gen_config,
)
from .gz_crm_index import clean_crm_domain, match_gz_customer, norm_company_name
from .lead_research import run_batch_research

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
TZ_MAP = {
    "vietnam": 7, "thailand": 7, "indonesia": 7, "cambodia": 7, "laos": 7,
    "singapore": 8, "malaysia": 8, "philippines": 8, "china": 8, "hong kong": 8, "taiwan": 8,
    "japan": 9, "korea": 9, "south korea": 9, "india": 5, "uae": 4, "united arab emirates": 4,
    "saudi arabia": 3, "egypt": 2, "morocco": 1, "tunisia": 1, "germany": 1, "france": 1, "uk": 0, "united kingdom": 0, "australia": 10,
    "south africa": 2, "kenya": 3, "tanzania": 3, "ghana": 0, "côte d'ivoire": 0, "cote d'ivoire": 0, "ivory coast": 0,
    "algeria": 1, "nigeria": 1, "senegal": 0, "mauritius": 4,
}


async def _find_website_gemini(name: str, country: str, city: str) -> dict[str, str]:
    allowed, _, _ = check_grounding_budget()
    if not allowed:
        return {}
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT base_url, api_key, default_model FROM llm_providers WHERE provider='gemini'")
            prov = cur.fetchone()
    if not prov or not prov.get("api_key") or not prov.get("base_url"):
        return {}
    loc = f"{city}, {country}" if city else country
    prompt = (
        f"Use Google Search to find the official company website of '{name}'" + (f" located in {loc}" if loc else "") + ".\n"
        "Strict rule: only return the company's own official website domain (NOT Facebook, LinkedIn, Instagram, YouTube, Wikipedia, or directory sites).\n"
        'Return ONLY JSON: {"website":"","city":"","summary":"","linkedin":"","instagram":""}'
    )
    base, model = prov["base_url"].rstrip("/"), prov.get("default_model") or "gemini-3.8-flash"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "tools": [{"google_search": {}}],
        "generationConfig": thinking_gen_config(model, "LOW", max_output_tokens=600),
    }
    t0 = time.perf_counter()
    ok, err, tin, tout, tth, gq = False, "", 0, 0, 0, 0
    try:
        async with httpx.AsyncClient(timeout=35.0) as client:
            r = await post_gemini_generate(client, f"{base}/models/{model}:generateContent", prov["api_key"], body)
        if r.status_code != 200:
            err = f"HTTP {r.status_code}: {r.text[:140]}"
            return {}
        raw = r.json() or {}
        tin, tout, tth, gq = parse_gemini_usage(raw)
        ok = True
        cand = (raw.get("candidates") or [{}])[0]
        txt = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts") or [])
        pos = txt.find("{")
        obj = json.JSONDecoder().raw_decode(txt[pos:])[0] if pos >= 0 else {}
        return {k: str(obj.get(k) or "").strip() for k in ("website", "city", "summary", "linkedin", "instagram")} if isinstance(obj, dict) else {}
    except Exception as exc:
        err = str(exc)[:180]
        return {}
    finally:
        log_gemini_usage(
            "target_search", model, ok, int((time.perf_counter() - t0) * 1000),
            tokens_in=tin, tokens_out=tout, thoughts_tokens=tth, grounding_queries=gq, grounded=True, error=err,
        )


async def _find_website_ddg(name: str, country: str) -> str:
    q_str = " ".join(x for x in (name, country, "official website") if x).strip()
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers=UA) as client:
            r = await client.get("https://html.duckduckgo.com/html/", params={"q": q_str})
        if r.status_code != 200:
            return ""
        for m in re.finditer(r'href=["\']([^"\']+)["\']', r.text, re.I):
            raw = m.group(1)
            if "uddg=" in raw:
                qs = parse_qs(urlparse(raw).query)
                cand = unquote((qs.get("uddg") or [""])[0])
            elif raw.startswith("http") and "duckduckgo.com" not in raw:
                cand = raw
            else:
                continue
            dom = clean_crm_domain(cand)
            if dom and not is_blocked_directory(dom):
                return f"https://{dom}"
    except Exception:
        pass
    return ""


async def _find_official_website(name: str, country: str, city: str) -> tuple[str, str, dict[str, str]]:
    ddg_url = await _find_website_ddg(name, country)
    if ddg_url:
        return ddg_url, "duckduckgo", {}
    meta = await _find_website_gemini(name, country, city)
    dom = clean_crm_domain(meta.get("website") or "")
    if dom and not is_blocked_directory(dom):
        return (meta["website"] if "://" in meta["website"] else f"https://{dom}"), "gemini_search", meta
    return "", "none", meta


def _find_local_lead(cur: Any, dom: str, name: str) -> dict[str, Any] | None:
    if dom:
        cur.execute("SELECT * FROM crm_leads WHERE domain <> '' AND lower(domain) = %s ORDER BY id LIMIT 1", (dom.lower(),))
        row = cur.fetchone()
        if row:
            return row
    cur.execute("SELECT * FROM crm_leads WHERE lower(name) = lower(%s) ORDER BY id LIMIT 1", (name.strip(),))
    row = cur.fetchone()
    if row:
        return row
    nn = norm_company_name(name)
    if nn:
        cur.execute("SELECT * FROM crm_leads ORDER BY id DESC LIMIT 300")
        for r in cur.fetchall():
            if norm_company_name(r.get("name") or "") == nn:
                return r
    return None


def _pack_gz(gz: dict[str, Any] | None, local: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if gz:
        return gz
    if local and local.get("gz_sync_status") in ("synced", "linked_existing") and local.get("gz_customer_code"):
        return {"code": local["gz_customer_code"], "owner_name": local.get("gz_owner_name") or "",
                "name": local.get("name") or "", "domain": local.get("domain") or "", "match_by": "已关联广州 CRM"}
    return None


async def lookup_target_company(name: str, country: str = "", city: str = "", website: str = "",
                                auto_research: bool = True, allow_existing_research: bool = False) -> dict[str, Any]:
    name, country, city, website = (name or "").strip()[:140], (country or "").strip()[:60], (city or "").strip()[:60], (website or "").strip()[:200]
    if not name:
        return {"status": "error", "message": "公司名称不能为空"}
    raw_dom = clean_crm_domain(website)

    with pool.connection() as conn:
        with conn.cursor() as cur:
            gz = match_gz_customer(cur, domain=raw_dom, name=name)
            local = _find_local_lead(cur, raw_dom, name)
            if local and gz and local.get("gz_sync_status") not in ("synced", "linked_existing"):
                cur.execute(
                    """UPDATE crm_leads SET gz_sync_status='linked_existing', gz_customer_code=%s,
                              gz_customer_uuid=%s, gz_owner_name=%s, updated_at=NOW() WHERE id=%s""",
                    (gz["code"][:40], gz["public_id"][:60], (gz["owner_name"] or "")[:60], local["id"]),
                )
                conn.commit()
                local["gz_sync_status"], local["gz_customer_code"], local["gz_owner_name"] = "linked_existing", gz["code"], gz["owner_name"] or ""
        conn.commit()

    if local:
        res_started = False
        if auto_research and local.get("research_status") in ("pending", "failed") and (not gz or allow_existing_research) and local.get("domain"):
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("UPDATE crm_leads SET research_status='running', updated_at=NOW() WHERE id=%s AND research_status IN ('pending','failed') RETURNING id", (local["id"],))
                    res_started = bool(cur.fetchone())
                conn.commit()
            if res_started:
                asyncio.create_task(run_batch_research([int(local["id"])]))
        gz_pack = _pack_gz(gz, local)
        msg = f"命中库内客户 #{local['id']}" + (f"（广州 CRM 已有 {gz_pack['code']} · 归属 {gz_pack.get('owner_name') or 'CRM'}）" if gz_pack else "") + ("，已补充启动深度背调" if res_started else "")
        return {"status": "gz_existing" if gz_pack else "lead_existing", "lead_id": local["id"], "name": local["name"],
                "country": local["country"], "domain": local["domain"], "gz_crm": gz_pack, "research_started": res_started, "message": msg}

    if gz and not allow_existing_research:
        return {"status": "gz_existing", "lead_id": None, "name": gz["name"] or name, "country": country or gz["country_code"],
                "domain": gz["domain"] or raw_dom, "gz_crm": gz, "research_started": False,
                "message": f"广州 CRM 已有客户（{gz['code']} · 归属 {gz['owner_name'] or 'CRM'} · {gz['match_by']}），已直接标注已有，不再重复建档"}

    cand_url, web_src, web_meta = (website if "://" in website else f"https://{raw_dom}", "user_input", {}) if raw_dom else (await _find_official_website(name, country, city))
    crawled = await crawl_company_site(cand_url) if cand_url else {}
    final_dom = clean_crm_domain(crawled.get("domain") or cand_url) or raw_dom
    final_url = crawled.get("final_url") or (f"https://{final_dom}" if final_dom else "")
    email0, phone0 = (crawled.get("emails") or [""])[0], (crawled.get("phones") or [""])[0]
    final_city = city or (web_meta.get("city") or "")[:60]

    with pool.connection() as conn:
        with conn.cursor() as cur:
            local2 = _find_local_lead(cur, final_dom, name)
            gz2 = gz or match_gz_customer(cur, domain=final_dom, name=name, emails=crawled.get("emails"), phones=crawled.get("phones"))
            if local2:
                if gz2 and local2.get("gz_sync_status") not in ("synced", "linked_existing"):
                    cur.execute(
                        """UPDATE crm_leads SET gz_sync_status='linked_existing', gz_customer_code=%s,
                                  gz_customer_uuid=%s, gz_owner_name=%s, updated_at=NOW() WHERE id=%s""",
                        (gz2["code"][:40], gz2["public_id"][:60], (gz2["owner_name"] or "")[:60], local2["id"]),
                    )
                    conn.commit()
                gz_pack = _pack_gz(gz2, local2)
                return {"status": "gz_existing" if gz_pack else "lead_existing", "lead_id": local2["id"], "name": local2["name"],
                        "country": local2["country"], "domain": local2["domain"] or final_dom, "gz_crm": gz_pack, "research_started": False,
                        "message": f"官网 {final_dom} 命中库内已有客户 #{local2['id']}" + (f"（广州 CRM {gz_pack['code']}）" if gz_pack else "")}
            if gz2 and not allow_existing_research:
                return {"status": "gz_existing", "lead_id": None, "name": gz2["name"] or name, "country": country or gz2["country_code"],
                        "domain": final_dom or gz2["domain"], "gz_crm": gz2, "research_started": False,
                        "message": f"已定位官网 {final_dom}，命中广州 CRM 已有客户（{gz2['code']} · 归属 {gz2['owner_name'] or 'CRM'} · {gz2['match_by']}），已直接标注已有"}

            will_res = bool(auto_research and final_dom)
            tz_off = TZ_MAP.get(country.lower(), 7)
            prof = {"name": {"v": name, "c": "f"}, "site": {"v": final_url or final_dom, "c": "f" if final_dom else "u"},
                    "country": {"v": country, "c": "f" if country else "u"}, "email": {"v": email0, "c": "f" if email0 else "u"},
                    "phone": {"v": phone0, "c": "f" if phone0 else "u"}, "emails_all": crawled.get("emails") or [],
                    "phones_all": crawled.get("phones") or [], "socials": [x for x in (web_meta.get("linkedin"), web_meta.get("instagram")) if x]}
            ai_note = (web_meta.get("summary") or f"指定公司精准查找（{country or '未指定国家'}）")[:300]
            cur.execute(
                """INSERT INTO crm_leads (name, country, city, tz_offset, lang, domain, email, phone, source, status, in_crm,
                                          research_status, profile_json, ai_note, gz_sync_status, gz_customer_code, gz_customer_uuid, gz_owner_name)
                   VALUES (%s,%s,%s,%s,'英语',%s,%s,%s,'指定公司搜索','pending_confirm',FALSE,%s,%s::jsonb,%s,%s,%s,%s,%s) RETURNING id""",
                (name, country, final_city, tz_off, final_dom, email0, phone0, "running" if will_res else "pending",
                 json.dumps(prof, ensure_ascii=False), ai_note, "linked_existing" if gz2 else "none",
                 gz2["code"][:40] if gz2 else "", gz2["public_id"][:60] if gz2 else "", (gz2.get("owner_name") or "")[:60] if gz2 else ""),
            )
            lead_id = int(cur.fetchone()["id"])
        conn.commit()

    if will_res:
        asyncio.create_task(run_batch_research([lead_id]))
    await emit_event("lead", "discovery", lead_id, "done",
                     f"指定精准查「{name}」：{final_dom or '未定位到官网'}" + (" · 已启动深度背调" if will_res else ""))
    msg = (f"已定位官网 {final_dom} 并建档 #{lead_id}" if final_dom else f"已建档 #{lead_id}（未定位到官网，可手动补充）") + ("，正在全自动深度背调 + 生成 PDF" if will_res else "")
    return {"status": "created", "lead_id": lead_id, "name": name, "country": country, "city": final_city,
            "domain": final_dom, "website": final_url, "email": email0, "phone": phone0, "gz_crm": gz2,
            "website_source": web_src, "research_started": will_res, "message": msg}


async def lookup_target_companies(items: list[dict[str, Any]], auto_research: bool = True, allow_existing_research: bool = False) -> dict[str, Any]:
    sem = asyncio.Semaphore(2)

    async def _one(it: dict[str, Any]) -> dict[str, Any]:
        async with sem:
            return await lookup_target_company(
                name=str(it.get("name") or ""), country=str(it.get("country") or ""), city=str(it.get("city") or ""),
                website=str(it.get("website") or ""), auto_research=auto_research, allow_existing_research=allow_existing_research,
            )

    clean = [it for it in items if str(it.get("name") or "").strip()][:30]
    results = await asyncio.gather(*(_one(it) for it in clean))
    counts = {
        "total": len(results),
        "created": sum(1 for r in results if r.get("status") == "created"),
        "gz_existing": sum(1 for r in results if r.get("status") == "gz_existing"),
        "lead_existing": sum(1 for r in results if r.get("status") == "lead_existing"),
        "research_started": sum(1 for r in results if r.get("research_started")),
    }
    return {"ok": True, "results": results, "counts": counts}
