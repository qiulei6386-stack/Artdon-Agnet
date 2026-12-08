"""Lead-search hit verification persistence, AI fit scoring & run stats computation."""
import json
from typing import Any
from .db import pool
from .disc_verify import Verifier, create_lead, find_by_domain, similar_for_review
from .events import emit_event
from .gz_crm_index import match_gz_customer

FAILED = ("failed", "quota", "unauthorized", "not_configured", "interrupted")
CHANNEL_ZH = {"web": "网页", "linkedin": "LinkedIn", "youtube": "YouTube", "instagram": "Instagram"}


def _q(sql: str, args: tuple = (), one: bool = False, many: bool = False) -> Any:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            out = cur.fetchone() if one else cur.fetchall() if many else None
        conn.commit()
    return out


async def event(run_id: int, kind: str, message: str, channel: str = "", channel_run_id: int | None = None,
                hit_id: int | None = None, lead_id: int | None = None, payload: dict | None = None) -> None:
    _q("""INSERT INTO discovery_events (run_id, channel_run_id, hit_id, lead_id, kind, channel, message, payload_json)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
       (run_id, channel_run_id, hit_id, lead_id, kind, channel, message, json.dumps(payload or {}, ensure_ascii=False)))
    level = "fail" if kind in ("channel_error", "run_failed") else "done" if kind in ("summary", "lead_new") else "run"
    try:
        await emit_event("lead", "discovery", run_id, level, f"搜客 #{run_id} · {message}", {"run_id": run_id, "kind": kind})
    except Exception:
        pass


def _keep_evidence(run: dict[str, Any], h: dict[str, Any], v: dict[str, Any], lead_id: int) -> None:
    """背调与初筛用的证据：官网页面原文 + 这条来源命中本身（命中的摘要不算官网自述）。"""
    from .rs_store import save_evidence
    sample = run["config_json"].get("sample", "")
    for p in (v.get("_crawled") or {}).get("pages") or []:
        save_evidence(lead_id, p["url"], p["title"], p["text"], "site_page", "discovery", run_id=run["id"], published_at=p.get("published", ""), sample=sample)
    save_evidence(lead_id, h["url"], h.get("title") or "", h.get("snippet") or "", h["source_kind"], "discovery_hit", run_id=run["id"], hit_id=h["id"], sample=sample)


async def _ai_fit(run: dict[str, Any], h: dict[str, Any], v: dict[str, Any], lead_id: int) -> None:
    """AI 匹配判断（推断，单独标注）：沿用原有评分函数；本地样例不调用模型；未配置模型时如实写明。"""
    if run["config_json"].get("sample"):
        ai = {"used": False, "note": "本地样例：未调用 AI"}
    else:
        import asyncio
        from .lead_discovery import get_auto_research_config, score_lead_with_llm
        from .lead_research import run_batch_research
        crawled = v.get("_crawled") or {}
        scored = await score_lead_with_llm({"name": h.get("claimed_name") or crawled.get("title", ""), "summary": h.get("snippet", "")}, crawled)
        fallback = scored.get("fit_reason", "").startswith("官网可访问，主营照明相关业务")
        ai = {"used": not fallback, "note": "未配置 AI 模型，以下为规则默认文字，需人工判断" if fallback else "AI 根据官网正文推断", **scored}
        prof_patch = {
            k: {"v": str(scored.get(src) or ""), "c": "i"}
            for k, src in (("type", "customer_type"), ("biz", "main_business"), ("fit_grade", "fit_grade"),
                           ("fit_score", "fit_score"), ("fit", "fit_reason"), ("suggested_product", "suggested_product"))
        }
        _q("UPDATE crm_leads SET profile_json = profile_json || %s::jsonb WHERE id=%s", (json.dumps(prof_patch, ensure_ascii=False), lead_id))
        try:
            fit_sc = int(scored.get("fit_score") or 0)
        except (TypeError, ValueError):
            fit_sc = 0
        enabled, min_score = get_auto_research_config()
        if enabled and (fit_sc >= min_score or (scored.get("fit_grade") == "A" and min_score <= 88)):
            claimed = _q(
                "UPDATE crm_leads SET research_status='running', updated_at=NOW() WHERE id=%s AND research_status='pending' RETURNING id",
                (lead_id,), one=True,
            )
            if claimed:
                asyncio.create_task(run_batch_research([lead_id]))
                try:
                    await emit_event("lead", "research", lead_id, "run", f"初筛 {fit_sc} 分（≥{min_score}分）：已自动触发深度背调")
                except Exception:
                    pass
    _q("UPDATE discovery_hits SET review_json = review_json || %s::jsonb WHERE id=%s", (json.dumps({"ai": ai}, ensure_ascii=False), h["id"]))


async def _process_hits(run: dict[str, Any], verifier: Verifier) -> None:
    hits = _q("SELECT * FROM discovery_hits WHERE run_id=%s AND outcome='pending' ORDER BY id", (run["id"],), many=True)
    target = run["config_json"]["target_new"]
    for h in hits:
        v = await verifier.check(h)
        fields = {k: v[k] for k in ("verify_status", "verify_reason", "verified_domain", "verified_url") if k in v}
        outcome, reason, lead_id, review = "unverified", v["verify_reason"], None, {}
        with pool.connection() as conn:
            with conn.cursor() as cur:
                if v["verify_status"] == "irrelevant":
                    outcome = "irrelevant"
                elif v["verify_status"] == "verified":
                    dom = v["verified_domain"]
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (dom,))  # 同一官网同时只允许一个事务决定新增或关联
                    existing = find_by_domain(cur, dom)
                    crawled = v.get("_crawled") or {}
                    gz = match_gz_customer(
                        cur, domain=dom,
                        name=h.get("claimed_name") or crawled.get("title") or (existing["name"] if existing else ""),
                        emails=crawled.get("emails"), phones=crawled.get("phones"),
                    )
                    if v.get("_strength") == "weak":
                        outcome, reason = "pending_review", "证据不足：仅检索摘要提到官网，平台页与官网未互相印证"
                        review = {"candidates": ([{**existing, "why": "官网相同"}] if existing else []) + similar_for_review(cur, h, v)}
                    elif existing:
                        cur.execute("SELECT 1 FROM discovery_hits WHERE run_id=%s AND lead_id=%s AND outcome='new' LIMIT 1", (run["id"], existing["id"]))
                        same_run_new = bool(cur.fetchone())
                        outcome = "new" if same_run_new else "existing"
                        lead_id = existing["id"]
                        if same_run_new:
                            reason = "同一家新客户的另一条来源证据（官网一致）"
                        elif existing.get("gz_sync_status") in ("synced", "linked_existing") and existing.get("gz_customer_code"):
                            gz_info = {"code": existing["gz_customer_code"], "owner_name": existing.get("gz_owner_name") or "SUKIE",
                                       "name": existing["name"], "domain": dom, "match_by": "官网域名一致"}
                            review = {"gz_crm": gz_info}
                            reason = f"广州 CRM 已有（{gz_info['code']} · 归属 {gz_info['owner_name']}），直接标注已有"
                        elif gz:
                            review = {"gz_crm": gz}
                            reason = f"广州 CRM 已有（{gz['code']} · 归属 {gz['owner_name'] or 'CRM'} · {gz['match_by']}），直接标注已有"
                        else:
                            reason = "官网域名与已有客户一致，只增加来源记录"
                    elif gz:
                        outcome, lead_id = "existing", None
                        review = {"gz_crm": gz}
                        reason = f"广州 CRM 已有（{gz['code']} · 归属 {gz['owner_name'] or 'CRM'} · {gz['match_by']}），直接标注已有，不再新建/背调"
                    else:
                        clash = [c for c in similar_for_review(cur, h, v) if c["why"] != "名称相近"]
                        if clash:
                            outcome, reason, review = "pending_review", "邮箱或电话与已有客户相同但官网不同，不自动合并", {"candidates": clash}
                        else:
                            cur.execute("SELECT COUNT(DISTINCT lead_id) AS n FROM discovery_hits WHERE run_id=%s AND outcome='new'", (run["id"],))
                            if int(cur.fetchone()["n"]) >= target:
                                outcome, reason = "skipped", f"已达本次新增上限 {target} 家，留待下次"
                            else:
                                lead_id, outcome, reason = create_lead(cur, run, h, v), "new", "新公司，已进入待确认"
                elif h["source_kind"] in ("linkedin_company", "youtube_channel", "youtube_video", "instagram_profile") and h.get("claimed_name"):
                    cand = similar_for_review(cur, h, v)
                    if cand:
                        outcome, reason, review = "pending_review", v["verify_reason"] + "；有名称相近的客户，需人工判断", {"candidates": cand}
                review = {**(h.get("review_json") or {}), **review}
                cur.execute(
                    """UPDATE discovery_hits SET verify_status=%s, verify_reason=%s, verified_domain=%s, verified_url=%s, located_json=%s::jsonb,
                              link_evidence=%s::jsonb, lead_id=%s, outcome=%s, outcome_reason=%s, review_json=%s::jsonb, updated_at=NOW() WHERE id=%s""",
                    (fields["verify_status"], fields["verify_reason"], fields.get("verified_domain", ""), fields.get("verified_url", ""),
                     json.dumps(v.get("located_json") or {}, ensure_ascii=False), json.dumps(v.get("link_evidence") or [], ensure_ascii=False),
                     lead_id, outcome, reason, json.dumps(review, ensure_ascii=False), h["id"]),
                )
            conn.commit()
        if outcome == "new" and reason == "新公司，已进入待确认":
            await _ai_fit(run, h, v, lead_id)
        if lead_id and outcome in ("new", "existing"):
            _keep_evidence(run, h, v, lead_id)
        ch = h["channel"]
        await event(run["id"], "verify", f"{CHANNEL_ZH[ch]} · {h['title'] or h['url']}：{v['verify_reason']}", ch, h["channel_run_id"], h["id"],
                    payload={"status": v["verify_status"]})
        first_new = outcome == "new" and reason == "新公司，已进入待确认"
        msg = {"new": "新增待确认客户" if first_new else "补充来源证据", "existing": "发现已有客户（只增加来源记录）", "pending_review": "待人工确认", "skipped": "跳过", "irrelevant": "已过滤无关网站", "unverified": "未核验，保留待复查"}[outcome]
        await event(run["id"], "lead_new" if first_new else "match", f"{msg}：{h['title'] or h['url']} · {reason}", ch, h["channel_run_id"], h["id"], lead_id)


def compute_stats(run_id: int) -> dict[str, Any]:
    """Fixed definitions: channel hits = source records; candidates = distinct companies; new = created by this run;
    existing = distinct existing customers matched; plus counts and reasons for failed / unverified / skipped."""
    rows = _q("SELECT channel, method, status, hit_count, error, attempt FROM discovery_channel_runs WHERE run_id=%s ORDER BY id", (run_id,), many=True)
    latest = {f"{r['channel']}:{r['method']}": r for r in rows}
    hits = _q("SELECT channel, outcome, outcome_reason, verify_status, verify_reason, lead_id, verified_domain, url FROM discovery_hits WHERE run_id=%s", (run_id,), many=True)
    companies = {str(h["lead_id"] or h["verified_domain"] or h["url"]) for h in hits if h["outcome"] != "irrelevant"}
    by_ch: dict[str, int] = {}
    for h in hits:
        by_ch[h["channel"]] = by_ch.get(h["channel"], 0) + 1

    def reasons(sel: list[dict[str, Any]], key: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for h in sel:
            out[h[key]] = out.get(h[key], 0) + 1
        return out
    unver, skipped = [h for h in hits if h["outcome"] == "unverified"], [h for h in hits if h["outcome"] == "skipped"]
    return {
        "channel_hits": by_ch, "candidates": len(companies),
        "new": len({h["lead_id"] for h in hits if h["outcome"] == "new"}),
        "existing": len({str(h["lead_id"] or h["verified_domain"] or h["url"]) for h in hits if h["outcome"] == "existing"}),
        "pending_review": sum(1 for h in hits if h["outcome"] == "pending_review"),
        "unverified": len(unver), "unverified_reasons": reasons(unver, "verify_reason"),
        "skipped": len(skipped), "skipped_reasons": reasons(skipped, "outcome_reason"),
        "irrelevant": sum(1 for h in hits if h["outcome"] == "irrelevant"),
        "channels": {k: {"status": v["status"], "hits": v["hit_count"], "error": v["error"], "attempt": v["attempt"]} for k, v in latest.items()},
        "failed_channels": [k for k, v in latest.items() if v["status"] in FAILED],
    }
