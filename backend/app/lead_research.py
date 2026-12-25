"""Step 2 Deep Customer Due-Diligence Engine: multi-page crawl + Gemini search + synthesis + PDF."""
from datetime import datetime, timezone
import asyncio
import json
from pathlib import Path
import re
import time
from typing import Any
import httpx
from .catalog_sync import pick_matching_products
from .config import settings
from .db import pool
from .deep_crawler import deep_crawl_company_site
from .dossier_pdf import generate_lead_dossier_pdf
from .events import emit_event
from .research_live import finish_live, report_stage, start_live
from .free_intel_service import REGISTRY_HINTS, fetch_free_deep_intel, merge_free_intel
from .gemini_guard import (
    check_grounding_budget, log_gemini_usage, parse_gemini_usage, post_gemini_generate, thinking_gen_config,
)
from .llm_service import run_task
from .social_intel_service import fetch_lead_social_intel, merge_social_intel, pick_best_email_and_contact
from .streetview_service import fetch_lead_streetview


def _extract_json_obj(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{[\s\S]*\}", text or "")
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


async def external_search_company_gemini(name: str, domain: str, country: str, city: str, address: str = "", note: str = "") -> tuple[str, list[dict[str, str]], dict[str, Any]]:
    allowed, used, limit = check_grounding_budget()
    if not allowed:
        return (f"已达今日 Gemini 联网搜索上限（{used}/{limit} 次），本次背调仅基于官网抓取与免费情报完成。", [], {})
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT base_url, api_key, default_model FROM llm_providers WHERE provider = 'gemini'")
            prov = cur.fetchone()
    if not prov or not prov["api_key"] or not prov["base_url"]:
        return ("Gemini API key not configured; skipped external Google Search.", [], {})

    base = prov["base_url"].rstrip("/")
    model = prov["default_model"] or "gemini-3.8-flash"
    loc = f"{city}, {country}" if city else country
    reg_hint = REGISTRY_HINTS.get((country or "").strip().lower(), "Search public business registry for official company registration ID, legal representative, incorporation date, and status.")
    hint_lines = "".join(x for x in [f"Known address: {address}\n" if address else "", f"CRM research note: {note}\n" if note else ""] if x)
    prompt = (
        f"Use Google Search to research B2B lighting company '{name}' (website: {domain}, location: {loc}).\n"
        f"{hint_lines}"
        f"Report ONLY verified facts found in search results (leave unknown strings \"\" and unknown lists []). Include:\n"
        f"1. Overview: business model, founding year, headquarters/showroom address, brands carried, decision makers.\n"
        f"2. Lighting projects/installations, recent hiring (designer/sales/engineer), and lighting tenders.\n"
        f"3. {reg_hint}\n"
        f"4. Official LinkedIn company URL (linkedin.com/company/...) and Instagram handle URL if confirmed.\n"
        'Return JSON: {"summary":"","projects":[""],"registry":{"reg_id":"","legal_rep":"","founded_date":"","reg_status":"","reg_address":"","source_url":""},"hiring":[""],"project_signals":[""],"socials":{"linkedin":"","instagram":""}}'
    )
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "tools": [{"google_search": {}}],
        "generationConfig": thinking_gen_config(model, "LOW", max_output_tokens=2200),
    }
    t0 = time.perf_counter()
    tin = tout = tth = gq = 0
    err = ""
    ok = False
    raw_json: dict[str, Any] = {}
    try:
        async with httpx.AsyncClient(timeout=65.0) as client:
            resp = await post_gemini_generate(client, f"{base}/models/{model}:generateContent", prov["api_key"], body)
            resp.raise_for_status()
            raw_json = resp.json()
            tin, tout, tth, gq = parse_gemini_usage(raw_json)
            ok = True
    except Exception as exc:
        err = str(exc)[:220]
        return (f"External Google Search error: {err}", [], {})
    finally:
        ms = int((time.perf_counter() - t0) * 1000)
        log_gemini_usage("research", model, ok, ms, tokens_in=tin, tokens_out=tout, thoughts_tokens=tth, grounding_queries=gq, grounded=True, error=err)

    cand0 = (raw_json.get("candidates") or [{}])[0]
    parts = (cand0.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts).strip()
    sources: list[dict[str, str]] = []
    seen_u: set[str] = set()
    for ch in (cand0.get("groundingMetadata") or {}).get("groundingChunks") or []:
        web = ch.get("web") or {}
        u = str(web.get("uri") or "").strip()
        title = str(web.get("title") or "").strip()
        if u and u not in seen_u:
            seen_u.add(u)
            sources.append({"title": title or u[:80], "url": u[:280]})
    obj = _extract_json_obj(text) or {}
    extra: dict[str, Any] = {}
    if obj:
        extra = {
            "status": "ok",
            "registry": obj.get("registry") if isinstance(obj.get("registry"), dict) else {},
            "hiring": obj.get("hiring") if isinstance(obj.get("hiring"), list) else [],
            "project_signals": obj.get("project_signals") if isinstance(obj.get("project_signals"), list) else [],
            "socials": obj.get("socials") if isinstance(obj.get("socials"), dict) else {},
        }
        lines = [str(obj.get("summary") or "").strip()]
        projs = [str(p).strip() for p in (obj.get("projects") or []) if str(p).strip()]
        if projs:
            lines.append("Projects: " + "; ".join(projs[:6]))
        text = "\n".join(x for x in lines if x) or text
    return (text[:3500], sources[:10], extra)


def _merge_verified_items(llm_items: list[Any], crawled_items: list[dict[str, str]], kind: str, limit: int) -> list[dict[str, str]]:
    """Merge the model's named items with what the crawler really found; every item carries its photo file (or "")."""
    by_url = {c.get("url", "").rstrip("/"): c for c in crawled_items if c.get("image")}
    by_name = {c["name"].lower(): c for c in crawled_items if c.get("image")}
    has_photos = bool(by_name)
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    used_img: set[str] = set()

    def photo(name: str, url: str) -> str:
        hit = by_name.get(name.lower()) or by_url.get((url or "").rstrip("/"))
        img = hit["image"] if hit else ""
        if not img or img in used_img:
            return ""
        used_img.add(img)
        return img

    for it in llm_items or []:
        if not isinstance(it, dict) or not it.get("name"):
            continue
        name = str(it["name"]).strip()[:100]
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        url = str(it.get("url") or "")[:260]
        base = {"name": name, "url": url, "image": photo(name, url)}
        if kind == "prod":
            out.append({**base, "category": str(it.get("category") or "")[:60], "highlights": str(it.get("highlights") or "")[:160]})
        else:
            out.append({**base, "sector": str(it.get("sector") or "")[:60], "details": str(it.get("details") or "")[:180]})
    for c in crawled_items:
        name = c["name"][:100]
        img = c.get("image", "")
        # 抓到了实拍图时，只补充带图的条目；没有图的纯链接标题多半是导航文字，不再凑数
        if name.lower() in seen or (has_photos and (not img or img in used_img)):
            continue
        seen.add(name.lower())
        used_img.add(img)
        base = {"name": name, "url": c.get("url", ""), "image": img}
        out.append({**base, "category": "", "highlights": ""} if kind == "prod" else {**base, "sector": "", "details": ""})
    out.sort(key=lambda x: 0 if x["image"] else 1)
    return out[:limit]


async def synthesize_dossier_with_llm(
    lead: dict[str, Any], crawled: dict[str, Any], ext_text: str, web_sources: list[dict[str, str]], matched_artdon: list[dict[str, str]]
) -> dict[str, Any]:
    sec = crawled.get("section_texts") or {}
    c_prods = crawled.get("products_found") or []
    c_cases = crawled.get("projects_found") or []
    brief = lambda items, n: json.dumps([{"name": x["name"], "url": x.get("url", "")} for x in items[:n]], ensure_ascii=False)
    art_lines = "\n".join(f"- {m['name']} ({m['category']}): {m['headline']} | {m['url']}" for m in matched_artdon)
    sys_p = (
        "你是 Artdon Lighting (https://artdonlighting.com) 的资深外贸客户背调分析师。\n"
        "请严格依据提供的【客户官网抓取内容】和【全网公开搜索结果】撰写中文企业背调 JSON 报告。"
        "绝对禁止编造任何未出现的邮箱、电话、成立年份、营业额、案例或链接；未查到的字段必须填空字符串 \"\"。"
    )
    usr_p = (
        f"客户：{lead['name']} | 国家：{lead['country']} {lead.get('city','')} | 域名：{crawled.get('domain') or lead.get('domain')}\n"
        f"官网标题：{crawled.get('title','')} | 描述：{crawled.get('meta_description','')}\n"
        f"官网抓取产品链接({len(c_prods)})：{brief(c_prods, 12)}\n"
        f"官网抓取案例链接({len(c_cases)})：{brief(c_cases, 10)}\n"
        f"官网正文分段(about/contact/products/projects/home)：\n{json.dumps(sec, ensure_ascii=False)[:5200]}\n\n"
        f"全网搜索结果(Gemini Google Search)：\n{ext_text[:2800]}\n\n"
        f"Artdon 拟推荐产品：\n{art_lines}\n\n"
        "请只输出一个 JSON 对象，键名严格为：\n"
        '{"executive_summary":"120字内中文核心结论","fit_grade":"A|B|C","fit_score":0,"fit_reason":"...",'
        '"company_profile":{"business_type":"","founded_year":"","headquarters_address":"","scale_and_showrooms":"","brands_carried":"","decision_makers":""},'
        '"website_products":[{"name":"","category":"","highlights":"","url":""}],'
        '"project_cases":[{"name":"","sector":"","details":"","url":""}],'
        '"external_intel":{"key_findings":[""]},'
        '"artdon_opportunity":{"pitch_angle":"","matched_artdon_products":[{"name":"","category":"","url":"","reason":""}],"risks_and_unknowns":[""]}}'
    )
    res = await run_task("enr", sys_p, usr_p)
    obj = _extract_json_obj(res["text"]) if res["used_llm"] else None
    if not obj:
        obj = {
            "executive_summary": f"{lead['name']} 为 {lead.get('country','')} 照明领域客户，官网可正常访问，已抓取产品与基础联系信息，请结合下方清单审核。",
            "fit_grade": "B",
            "fit_score": 72,
            "fit_reason": "官网具备真实业务信息，待进一步核实商业照明产品线与采购体量。",
            "company_profile": {},
            "website_products": [],
            "project_cases": [],
            "external_intel": {"key_findings": [x for x in ext_text.splitlines()[:4] if x.strip()]},
            "artdon_opportunity": {
                "pitch_angle": "以 Artdon 导轨射灯、嵌入式筒灯与磁吸轨道系统切入，先寄送规格书与目录样品。",
                "matched_artdon_products": [{"name": m["name"], "category": m["category"], "url": m["url"], "reason": "品类契合"} for m in matched_artdon],
                "risks_and_unknowns": ["采购决策人及年采购量待人工核实"],
            },
        }

    emails = list(dict.fromkeys(([lead["email"]] if lead.get("email") else []) + (crawled.get("emails") or [])))
    phones = list(dict.fromkeys(([lead["phone"]] if lead.get("phone") else []) + (crawled.get("phones") or [])))
    grade = obj.get("fit_grade") if obj.get("fit_grade") in ("A", "B", "C") else "B"
    opp = obj.get("artdon_opportunity") if isinstance(obj.get("artdon_opportunity"), dict) else {}
    if not opp.get("matched_artdon_products") and matched_artdon:
        opp["matched_artdon_products"] = [{"name": m["name"], "category": m["category"], "url": m["url"], "reason": "官网产品库匹配"} for m in matched_artdon]
    ext_in = obj.get("external_intel") if isinstance(obj.get("external_intel"), dict) else {}
    ext_in["web_sources"] = web_sources

    return {
        "executive_summary": str(obj.get("executive_summary") or ""),
        "fit_grade": grade,
        "fit_score": int(obj.get("fit_score") or 75),
        "fit_reason": str(obj.get("fit_reason") or ""),
        "company_profile": obj.get("company_profile") if isinstance(obj.get("company_profile"), dict) else {},
        "contacts_verified": {
            "website": crawled.get("final_url") or (f"https://{lead['domain']}" if lead.get("domain") else ""),
            "emails": emails[:5],
            "phones": phones[:5],
            "whatsapp": crawled.get("whatsapp") or [],
            "socials": crawled.get("socials") or [],
        },
        "website_products": _merge_verified_items(obj.get("website_products") or [], c_prods, "prod", 15),
        "project_cases": _merge_verified_items(obj.get("project_cases") or [], c_cases, "case", 12),
        "gallery": (crawled.get("gallery") or [])[:18],
        "external_intel": ext_in,
        "artdon_opportunity": opp,
        "evidence_urls": crawled.get("evidence_urls") or [],
        "researched_at": datetime.now(timezone.utc).isoformat(),
    }


async def run_deep_research(lead_id: int) -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
            if not lead:
                raise RuntimeError("Lead not found")
            cur.execute("UPDATE crm_leads SET research_status = 'running', updated_at = NOW() WHERE id = %s", (lead_id,))
        conn.commit()

    start_live(lead_id, lead["name"])
    try:
        await report_stage(lead_id, 1, "抓取官网", "正在抓取官网产品与项目案例", 12)
        site_url = lead["domain"] or (lead.get("profile_json") or {}).get("site", {}).get("v") or ""
        img_dir = Path(settings.pdf_dir) / "dossier_img" / f"lead_{lead_id}"
        crawled = await deep_crawl_company_site(site_url, img_dir)
        await report_stage(lead_id, 2, "全网检索", "正在通过 Gemini 检索全网公开情报", 32)
        crm_addr = str(((lead.get("profile_json") or {}).get("address") or {}).get("v") or "").strip()
        crm_note = str(lead.get("review_note") or "").strip()
        ext_text, web_sources, ext_extra = await external_search_company_gemini(lead["name"], lead["domain"], lead["country"], lead["city"], crm_addr, crm_note)
        matched = pick_matching_products(lead, limit=3)
        await report_stage(lead_id, 3, "AI 分析", "正在综合分析画像与 Artdon 产品匹配度", 52)
        research = await synthesize_dossier_with_llm(lead, crawled, ext_text, web_sources, matched)
        await report_stage(lead_id, 4, "抓街景图", "正在抓取 Google 街景与展厅实拍", 68)
        sv = await fetch_lead_streetview(lead, (research.get("company_profile") or {}).get("headquarters_address") or crm_addr, img_dir)
        research["streetview"] = sv
        cp_obj = research.setdefault("company_profile", {})
        if not cp_obj.get("headquarters_address") and sv.get("formatted_address"):
            cp_obj["headquarters_address"] = sv["formatted_address"]
        old_hunter = ((lead.get("research_json") or {}).get("social_intel") or {}).get("hunter")
        await report_stage(lead_id, 5, "工商社媒", "正在核查工商信息、PDF 目录与社媒决策人", 82)
        intel, free_intel = await asyncio.gather(
            fetch_lead_social_intel(lead, crawled.get("socials") or [], include_hunter=int(research.get("fit_score") or 0) >= 85, existing_hunter=old_hunter, external_socials=ext_extra.get("socials")),
            fetch_free_deep_intel(lead, crawled.get("pdf_urls") or [], external_registry=ext_extra),
        )
        merge_social_intel(research, intel)
        merge_free_intel(research, free_intel)
        await report_stage(lead_id, 6, "生成 PDF", "正在生成图文 A4 中文背调 PDF", 92)
        pdf_path = generate_lead_dossier_pdf(lead, research)

        cv = research["contacts_verified"]
        cp = research["company_profile"]
        new_email, new_contact = pick_best_email_and_contact(lead, research, intel)
        new_phone = lead["phone"] or (cv["phones"][0] if cv["phones"] else "")
        prof = dict(lead.get("profile_json") or {})
        prof.update({
            "email": {"v": new_email, "c": "f" if new_email else "u"},
            "phone": {"v": new_phone, "c": "f" if new_phone else "u"},
            "contact": {"v": new_contact, "c": "f" if new_contact else "u"},
            "fit_grade": {"v": research["fit_grade"], "c": "i"},
            "fit": {"v": research["fit_reason"], "c": "i"},
            "biz": {"v": cp.get("business_type") or research["executive_summary"][:80], "c": "i"},
            "address": {"v": cp.get("headquarters_address") or "", "c": "f" if cp.get("headquarters_address") else "u"},
            "product_count": len(research["website_products"]),
            "case_count": len(research["project_cases"]),
            "evidence_urls": research["evidence_urls"],
        })
        top_p = "、".join(p["name"] for p in research["website_products"][:4]) or "暂无"
        top_c = "、".join(c["name"] for c in research["project_cases"][:3]) or "暂无"
        ai_note = (
            f"【{research['fit_grade']}级 {research['fit_score']}分】{research['executive_summary']}\n"
            f"官网代表产品({len(research['website_products'])})：{top_p}\n"
            f"项目案例({len(research['project_cases'])})：{top_c}\n"
            f"切入建议：{research['artdon_opportunity'].get('pitch_angle', '')}"
        )
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """UPDATE crm_leads
                       SET research_status='done', research_json=%s::jsonb, dossier_pdf_path=%s, researched_at=NOW(),
                           email=%s, phone=%s, contact=%s, profile_json=%s::jsonb, ai_note=%s,
                           gz_sync_status = CASE WHEN in_crm = TRUE AND gz_sync_status IN ('synced', 'linked_existing') THEN 'pending' ELSE gz_sync_status END,
                           updated_at=NOW()
                       WHERE id=%s RETURNING *""",
                    (json.dumps(research, ensure_ascii=False), pdf_path, new_email, new_phone, new_contact, json.dumps(prof, ensure_ascii=False), ai_note, lead_id),
                )
                updated = cur.fetchone()
            conn.commit()
        await emit_event("lead", "research", lead_id, "done", f"背调 PDF 已就绪：{lead['name']}（产品 {len(research['website_products'])} 项 / 案例 {len(research['project_cases'])} 项）")
        return updated
    except Exception as exc:
        err_msg = str(exc)[:220]
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE crm_leads SET research_status='failed', research_json=%s::jsonb, updated_at=NOW() WHERE id=%s",
                    (json.dumps({"error": err_msg}, ensure_ascii=False), lead_id),
                )
            conn.commit()
        await emit_event("lead", "research", lead_id, "fail", f"背调失败（{lead['name']}）：{err_msg}", payload={"lead_id": lead_id, "name": lead["name"], "error": err_msg})
        raise
    finally:
        finish_live(lead_id)


async def run_batch_research(lead_ids: list[int]) -> None:
    for lid in lead_ids:
        try:
            await run_deep_research(lid)
        except Exception:
            pass
