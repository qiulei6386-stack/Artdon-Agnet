"""Real B2B lead discovery via Gemini Google Search Grounding + website crawler + LLM grading."""
import asyncio
import json
import re
import time
from typing import Any
import httpx
from .crawler import crawl_company_site, is_blocked_directory, normalize_domain
from .db import pool
from .events import emit_event
from .lead_research import run_batch_research
from .llm_service import run_task


def get_auto_research_config() -> tuple[bool, int]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT endpoint_url, status FROM system_configs WHERE sys_key = 'auto_research_min_score'")
            row = cur.fetchone()
    if not row:
        return (True, 85)
    enabled = (row.get("status") or "enabled") != "disabled"
    try:
        min_score = max(0, min(100, int(row.get("endpoint_url") or 85)))
    except ValueError:
        min_score = 85
    return (enabled, min_score)


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    m = re.search(r"\[[\s\S]*\]", text or "")
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
        return [x for x in arr if isinstance(x, dict)]
    except Exception:
        return []


def _extract_json_obj(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{[\s\S]*\}", text or "")
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


async def search_candidates_gemini(country: str, city: str, keywords: str, max_results: int) -> list[dict[str, str]]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT base_url, api_key, default_model FROM llm_providers WHERE provider = 'gemini'")
            prov = cur.fetchone()
    if not prov or not prov["api_key"] or not prov["base_url"]:
        raise RuntimeError("请先在「服务端模型」中配置 Google Gemini API Key")

    base = prov["base_url"].rstrip("/")
    model = prov["default_model"] or "gemini-2.5-flash"
    loc = f"{city}, {country}" if city else country
    prompt = (
        f"Use Google Search to find {max_results} real, independent commercial lighting distributors, "
        f"LED lighting project contractors, or lighting showrooms in {loc} matching '{keywords}'.\n"
        "Exclude social media (Facebook, LinkedIn, Instagram), B2B marketplaces (Alibaba, Shopee, Lazada), and directories.\n"
        "Return ONLY a JSON array of objects with exact fields: "
        '[{"name":"Company Name","website":"https://...","city":"City","summary":"1-sentence note"}].'
    )
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]}
    t0 = time.perf_counter()
    tin = tout = 0
    err = ""
    raw_json: dict[str, Any] = {}
    ok = False
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                f"{base}/models/{model}:generateContent",
                headers={"x-goog-api-key": prov["api_key"], "content-type": "application/json"},
                json=body,
            )
            resp.raise_for_status()
            raw_json = resp.json()
            meta = raw_json.get("usageMetadata") or {}
            tin, tout = int(meta.get("promptTokenCount", 0)), int(meta.get("candidatesTokenCount", 0))
            ok = True
    except Exception as exc:
        err = str(exc)[:220]
        raise RuntimeError(f"Gemini 联网搜客调用失败：{err}")
    finally:
        ms = int((time.perf_counter() - t0) * 1000)
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO llm_usage_logs (task_key, provider, model, ok, latency_ms, tokens_in, tokens_out, error)
                       VALUES ('discover', 'gemini', %s, %s, %s, %s, %s, %s)""",
                    (model, ok, ms, tin, tout, err),
                )
            conn.commit()

    cand0 = (raw_json.get("candidates") or [{}])[0]
    parts = (cand0.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts)
    items = _extract_json_array(text)

    merged: list[dict[str, str]] = []
    seen_hosts: set[str] = set()
    for it in items:
        site = str(it.get("website") or "").strip()
        dom = normalize_domain(site)
        if not site or is_blocked_directory(dom) or dom in seen_hosts:
            continue
        seen_hosts.add(dom)
        merged.append({"name": str(it.get("name") or dom)[:120], "website": site, "city": str(it.get("city") or city), "summary": str(it.get("summary") or "")})

    chunks = (cand0.get("groundingMetadata") or {}).get("groundingChunks") or []
    for ch in chunks:
        web = ch.get("web") or {}
        uri = str(web.get("uri") or "").strip()
        title = str(web.get("title") or "").strip()
        if not uri:
            continue
        if len(merged) >= max_results + 2:
            break
        dom = normalize_domain(uri)
        if "vertexaisearch.cloud.google.com" in dom:
            merged.append({"name": title or "Candidate", "website": uri, "city": city, "summary": "From Google Search grounding"})
        elif not is_blocked_directory(dom) and dom not in seen_hosts:
            seen_hosts.add(dom)
            merged.append({"name": title or dom, "website": uri, "city": city, "summary": "From Google Search grounding"})
    return merged[: max_results + 2]


async def score_lead_with_llm(candidate: dict[str, str], crawled: dict[str, Any]) -> dict[str, Any]:
    fallback = {
        "customer_type": "商业照明经销商 / 工程客户",
        "main_business": candidate.get("summary") or crawled.get("title") or "商业照明业务",
        "fit_grade": "B",
        "fit_score": 78,
        "fit_reason": "官网可访问，主营照明相关业务，建议进一步核实导轨射灯/筒灯采购需求",
        "suggested_product": "导轨射灯 / 嵌入式筒灯",
        "unknowns": ["采购负责人", "年采购量"],
    }
    sys_p = (
        "你是商业照明工厂 Artdon Lighting（产品：导轨射灯、嵌入式筒灯、磁吸轨道灯）的外贸分析师。"
        "只依据提供的官网正文分析，禁止编造任何邮箱、电话或认证。"
    )
    usr_p = (
        f"公司：{candidate['name']} | 域名：{crawled.get('domain')} | 标题：{crawled.get('title')}\n"
        f"已抓到邮箱：{crawled.get('emails')} | 电话：{crawled.get('phones')}\n"
        f"官网正文摘要：\n{crawled.get('text_snippet', '')[:2000]}\n\n"
        '请只输出一个 JSON 对象，fit_score 为 0-100 匹配分数（85分以上表示高度匹配商业/工程照明采购）：'
        '{"customer_type":"","main_business":"","fit_grade":"A|B|C","fit_score":86,"fit_reason":"","suggested_product":"","unknowns":[]}'
    )
    res = await run_task("enr", sys_p, usr_p)
    if res["used_llm"]:
        obj = _extract_json_obj(res["text"])
        if obj and obj.get("fit_grade") in ("A", "B", "C"):
            g = obj["fit_grade"]
            raw_sc = obj.get("fit_score")
            try:
                sc = int(raw_sc) if raw_sc is not None else (90 if g == "A" else 78 if g == "B" else 62)
            except (TypeError, ValueError):
                sc = 90 if g == "A" else 78 if g == "B" else 62
            obj["fit_score"] = max(0, min(100, sc))
            return obj
    return fallback


async def execute_discovery_run(run_id: int, country: str, city: str, tz_offset: int, keywords: str, max_results: int, campaign_id: int | None = None) -> None:
    details: list[dict[str, Any]] = []
    created_scored: list[tuple[int, int]] = []
    verified = created = skipped = found_raw = 0
    try:
        await emit_event("lead", "discovery", run_id, "run", f"开始联网搜客：{country} {city}（{keywords}）")
        candidates = await search_candidates_gemini(country, city, keywords, max_results)
        found_raw = len(candidates)
        seen_real_domains: set[str] = set()

        for cand in candidates:
            if created >= max_results:
                break
            crawled = await crawl_company_site(cand["website"])
            if not crawled.get("reachable"):
                details.append({"name": cand["name"], "website": cand["website"], "status": f"unreachable:{crawled.get('error', '')}"})
                continue
            dom = crawled["domain"]
            if dom in seen_real_domains:
                continue
            seen_real_domains.add(dom)
            verified += 1

            email0 = (crawled.get("emails") or [""])[0]
            phone0 = (crawled.get("phones") or [""])[0]
            ph_digits = re.sub(r"\D", "", phone0)
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """SELECT id FROM crm_leads
                           WHERE (domain <> '' AND lower(domain) = %s)
                              OR (email <> '' AND lower(email) = %s AND %s <> '')
                              OR (phone <> '' AND regexp_replace(phone, '\\D', '', 'g') = %s AND %s <> '')
                           LIMIT 1""",
                        (dom, email0, email0, ph_digits, ph_digits),
                    )
                    dup = cur.fetchone()
            if dup:
                skipped += 1
                details.append({"name": cand["name"], "domain": dom, "status": "duplicate", "lead_id": dup["id"]})
                continue

            scored = await score_lead_with_llm(cand, crawled)
            fit_sc = int(scored.get("fit_score") or 75)
            prof = {
                "name": {"v": cand["name"], "c": "f"},
                "site": {"v": crawled["final_url"], "c": "f"},
                "country": {"v": f"{country}{(' · ' + city) if city else ''}", "c": "f"},
                "email": {"v": email0, "c": "f" if email0 else "u"},
                "phone": {"v": phone0, "c": "f" if phone0 else "u"},
                "whatsapp": {"v": (crawled.get("whatsapp") or [""])[0], "c": "f" if crawled.get("whatsapp") else "u"},
                "type": {"v": str(scored.get("customer_type") or ""), "c": "i"},
                "biz": {"v": str(scored.get("main_business") or ""), "c": "i"},
                "fit_grade": {"v": str(scored.get("fit_grade") or "B"), "c": "i"},
                "fit_score": {"v": fit_sc, "c": "i"},
                "fit": {"v": str(scored.get("fit_reason") or ""), "c": "i"},
                "suggested_product": {"v": str(scored.get("suggested_product") or ""), "c": "i"},
                "emails_all": crawled.get("emails", []),
                "phones_all": crawled.get("phones", []),
                "evidence_urls": crawled.get("evidence_urls", []),
            }
            ai_note = f"【评级 {prof['fit_grade']['v']} · {fit_sc}分】{prof['fit']['v']}\n主营：{prof['biz']['v']}\n建议主推：{prof['suggested_product']['v']}"
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """INSERT INTO crm_leads
                           (name, country, city, tz_offset, lang, domain, email, phone, source, status, in_crm, profile_json, ai_note)
                           VALUES (%s,%s,%s,%s,'英语',%s,%s,%s,'联网搜客(Gemini+官网核验)','pending_confirm',FALSE,%s::jsonb,%s)
                           RETURNING id""",
                        (cand["name"], country, city, tz_offset, dom, email0, phone0, json.dumps(prof, ensure_ascii=False), ai_note),
                    )
                    new_id = cur.fetchone()["id"]
                conn.commit()
            created += 1
            created_scored.append((int(new_id), fit_sc))
            details.append({"name": cand["name"], "domain": dom, "grade": prof["fit_grade"]["v"], "score": fit_sc, "email": email0, "status": "created", "lead_id": new_id})

        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """UPDATE lead_discovery_runs
                       SET status='done', found_raw=%s, verified_sites=%s, created_leads=%s, skipped_duplicates=%s,
                           details_json=%s::jsonb, finished_at=NOW()
                       WHERE id=%s""",
                    (found_raw, verified, created, skipped, json.dumps(details, ensure_ascii=False), run_id),
                )
                if campaign_id:
                    cur.execute("UPDATE lead_search_campaigns SET last_run_at = NOW() WHERE id = %s", (campaign_id,))
            conn.commit()
        enabled_auto, min_score = get_auto_research_config()
        auto_ids = [lid for lid, sc in created_scored if enabled_auto and sc >= min_score]
        if auto_ids:
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("UPDATE crm_leads SET research_status = 'running', updated_at = NOW() WHERE id = ANY(%s)", (auto_ids,))
                conn.commit()
            asyncio.create_task(run_batch_research(auto_ids))
        await emit_event("lead", "discovery", run_id, "done", f"搜客完成：新增 {created} 家（{len(auto_ids)} 家 ≥{min_score}分 已自动触发深度背调）")
    except Exception as exc:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE lead_discovery_runs SET status='failed', error=%s, finished_at=NOW() WHERE id=%s",
                    (str(exc)[:240], run_id),
                )
            conn.commit()
        await emit_event("lead", "discovery", run_id, "fail", f"搜客任务失败：{str(exc)[:180]}")
