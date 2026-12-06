"""Run executor for the lead-search agent: frozen config, per-channel runs, step-by-step persistence, events,
stats with fixed definitions, retry of failed channels only, and resume after a restart."""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from .db import pool
from .disc_channels import ADAPTERS, METHODS, ChannelError, Ctx, plan_methods
from .disc_config import summary_lines, user_terms
from .disc_verify import Verifier, create_lead, find_by_domain, similar_for_review
from .events import emit_event

FAILED = ("failed", "quota", "unauthorized", "not_configured", "interrupted")
_active: set[int] = set()
_sem = asyncio.Semaphore(3)
CHANNEL_ZH = {"web": "网页", "linkedin": "LinkedIn", "youtube": "YouTube"}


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


def _sample_ctx(cfg: dict[str, Any], attempt: int = 1) -> Ctx:
    if not cfg.get("sample"):
        return Ctx()
    from .disc_samples import transport_for
    return Ctx(transport=transport_for(cfg["sample"], attempt), sample=cfg["sample"])


async def create_run(cfg: dict[str, Any], trigger: str, plan_id: int | None, scheduled_for: datetime | None = None,
                     idem_key: str | None = None, note: str = "", start: bool = True) -> tuple[int, bool]:
    """Insert a run with its frozen config and one queued row per channel. Returns (run_id, created)."""
    m = cfg["market"]
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO lead_discovery_runs (campaign_id, country, city, keywords, status, trigger, config_json, scheduled_for, idem_key, note, heartbeat_at)
                   VALUES (%s,%s,%s,%s,'queued',%s,%s::jsonb,%s,%s,%s,NOW()) ON CONFLICT (idem_key) WHERE idem_key IS NOT NULL DO NOTHING RETURNING id""",
                (plan_id, m["country"], m["city"], cfg["product_terms"], trigger, json.dumps({**cfg, "summary": summary_lines(cfg)}, ensure_ascii=False),
                 scheduled_for, idem_key, note),
            )
            row = cur.fetchone()
            if not row:
                cur.execute("SELECT id FROM lead_discovery_runs WHERE idem_key = %s", (idem_key,))
                return int(cur.fetchone()["id"]), False
            run_id = int(row["id"])
            for key in plan_methods(cfg):
                ch, method = key.split(":")
                cur.execute("INSERT INTO discovery_channel_runs (run_id, channel, method, provider, user_terms) VALUES (%s,%s,%s,%s,%s)",
                            (run_id, ch, method, METHODS[key]["provider"], user_terms(cfg)))
        conn.commit()
    who = {"manual": "手动触发", "schedule": "定时触发", "retry": "重试", "import": "人工导入"}.get(trigger, trigger)
    await event(run_id, "trigger", f"{who}" + (f"（{note}）" if note else "") + "，配置已冻结", payload={"summary": summary_lines(cfg)})
    if start:
        asyncio.create_task(execute(run_id))
    return run_id, True


async def _heartbeat(run_id: int, stop: asyncio.Event) -> None:
    while not stop.is_set():
        _q("UPDATE lead_discovery_runs SET heartbeat_at = NOW() WHERE id = %s", (run_id,))
        try:
            await asyncio.wait_for(stop.wait(), timeout=10)
        except asyncio.TimeoutError:
            pass


async def _run_channel(run: dict[str, Any], cr: dict[str, Any]) -> None:
    key = f"{cr['channel']}:{cr['method']}"
    label = METHODS[key]["label"]
    _q("UPDATE discovery_channel_runs SET status='running', started_at=NOW(), error='' WHERE id=%s", (cr["id"],))
    await event(run["id"], "channel_start", f"{CHANNEL_ZH[cr['channel']]} 开始查询（{label}）", cr["channel"], cr["id"])
    try:
        res = await ADAPTERS[key](run["config_json"], _sample_ctx(run["config_json"], cr["attempt"]))
    except ChannelError as exc:
        _q("UPDATE discovery_channel_runs SET status=%s, error=%s, finished_at=NOW() WHERE id=%s", (exc.status, str(exc)[:400], cr["id"]))
        await event(run["id"], "channel_error", f"{CHANNEL_ZH[cr['channel']]}：{exc}", cr["channel"], cr["id"], payload={"status": exc.status})
        return
    except Exception as exc:  # 未预料的错误也要落库，不能卡在「运行中」
        _q("UPDATE discovery_channel_runs SET status='failed', error=%s, finished_at=NOW() WHERE id=%s", (f"内部错误：{exc}"[:400], cr["id"]))
        await event(run["id"], "channel_error", f"{CHANNEL_ZH[cr['channel']]}：内部错误 {str(exc)[:160]}", cr["channel"], cr["id"], payload={"status": "failed"})
        return
    saved = 0
    for h in res.hits:
        row = _q("""INSERT INTO discovery_hits (run_id, channel_run_id, channel, method, provider, source_kind, url, title, snippet, platform_id,
                                                claimed_name, claimed_website, query_sent, review_json)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT (run_id, channel, method, url) DO NOTHING RETURNING id""",
                 (run["id"], cr["id"], cr["channel"], cr["method"], res.provider, h["source_kind"], h["url"], h.get("title", ""), h.get("snippet", ""),
                  h.get("platform_id", ""), h.get("claimed_name", ""), h.get("claimed_website", ""), h.get("query_sent", ""),
                  json.dumps({"extra": h.get("extra") or {}}, ensure_ascii=False)), one=True)
        if row:
            saved += 1
    status = "ok" if res.hits else "zero"
    _q("""UPDATE discovery_channel_runs SET status=%s, sent_queries=%s::jsonb, returned_queries=%s::jsonb, hit_count=%s, quota_used=%s, provider=%s, finished_at=NOW()
          WHERE id=%s""",
       (status, json.dumps(res.sent, ensure_ascii=False), json.dumps(res.returned, ensure_ascii=False) if res.returned is not None else None,
        len(res.hits), res.quota_used, res.provider, cr["id"]))
    await event(run["id"], "channel_result",
                f"{CHANNEL_ZH[cr['channel']]} 发出 {len(res.sent)} 条查询，命中 {len(res.hits)} 条来源" + ("（成功但零结果）" if not res.hits else ""),
                cr["channel"], cr["id"], payload={"sent": res.sent, "returned": res.returned})


async def _process_hits(run: dict[str, Any], verifier: Verifier) -> None:
    hits = _q("SELECT * FROM discovery_hits WHERE run_id=%s AND outcome='pending' ORDER BY id", (run["id"],), many=True)
    target = run["config_json"]["target_new"]
    for h in hits:
        v = await verifier.check(h)
        fields = {k: v[k] for k in ("verify_status", "verify_reason", "verified_domain", "verified_url") if k in v}
        outcome, reason, lead_id, review = "unverified", v["verify_reason"], None, {}
        with pool.connection() as conn:
            with conn.cursor() as cur:
                if v["verify_status"] == "verified":
                    dom = v["verified_domain"]
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (dom,))  # 同一官网同时只允许一个事务决定新增或关联
                    existing = find_by_domain(cur, dom)
                    if v.get("_strength") == "weak":
                        outcome, reason = "pending_review", "证据不足：仅检索摘要提到官网，平台页与官网未互相印证"
                        review = {"candidates": ([{**existing, "why": "官网相同"}] if existing else []) + similar_for_review(cur, h, v)}
                    elif existing:
                        cur.execute("SELECT 1 FROM discovery_hits WHERE run_id=%s AND lead_id=%s AND outcome='new' LIMIT 1", (run["id"], existing["id"]))
                        same_run_new = bool(cur.fetchone())
                        outcome = "new" if same_run_new else "existing"
                        lead_id = existing["id"]
                        reason = "同一家新客户的另一条来源证据（官网一致）" if same_run_new else "官网域名与已有客户一致，只增加来源记录"
                    else:
                        clash = similar_for_review(cur, h, v)
                        clash = [c for c in clash if c["why"] != "名称相近"]
                        if clash:
                            outcome, reason, review = "pending_review", "邮箱或电话与已有客户相同但官网不同，不自动合并", {"candidates": clash}
                        else:
                            cur.execute("SELECT COUNT(DISTINCT lead_id) AS n FROM discovery_hits WHERE run_id=%s AND outcome='new'", (run["id"],))
                            if int(cur.fetchone()["n"]) >= target:
                                outcome, reason = "skipped", f"已达本次新增上限 {target} 家，留待下次"
                            else:
                                lead_id, outcome, reason = create_lead(cur, run, h, v), "new", "新公司，已进入待确认"
                elif h["source_kind"] in ("linkedin_company", "youtube_channel", "youtube_video") and h.get("claimed_name"):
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
        msg = {"new": "新增待确认客户" if first_new else "补充来源证据", "existing": "发现已有客户（只增加来源记录）", "pending_review": "待人工确认", "skipped": "跳过", "unverified": "未核验，保留待复查"}[outcome]
        await event(run["id"], "lead_new" if first_new else "match", f"{msg}：{h['title'] or h['url']} · {reason}", ch, h["channel_run_id"], h["id"], lead_id)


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
        from .lead_discovery import score_lead_with_llm
        from .llm_service import run_task  # noqa: F401  (确认模型路由可用)
        crawled = v.get("_crawled") or {}
        scored = await score_lead_with_llm({"name": h.get("claimed_name") or crawled.get("title", ""), "summary": h.get("snippet", "")}, crawled)
        fallback = scored.get("fit_reason", "").startswith("官网可访问，主营照明相关业务")
        ai = {"used": not fallback, "note": "未配置 AI 模型，以下为规则默认文字，需人工判断" if fallback else "AI 根据官网正文推断", **scored}
        prof_patch = {k: {"v": str(scored.get(src) or ""), "c": "i"} for k, src in (("type", "customer_type"), ("biz", "main_business"), ("fit_grade", "fit_grade"), ("fit", "fit_reason"), ("suggested_product", "suggested_product"))}
        _q("UPDATE crm_leads SET profile_json = profile_json || %s::jsonb WHERE id=%s", (json.dumps(prof_patch, ensure_ascii=False), lead_id))
    _q("UPDATE discovery_hits SET review_json = review_json || %s::jsonb WHERE id=%s", (json.dumps({"ai": ai}, ensure_ascii=False), h["id"]))


def compute_stats(run_id: int) -> dict[str, Any]:
    """Fixed definitions: channel hits = source records; candidates = distinct companies; new = created by this run;
    existing = distinct existing customers matched; plus counts and reasons for failed / unverified / skipped."""
    rows = _q("SELECT channel, method, status, hit_count, error, attempt FROM discovery_channel_runs WHERE run_id=%s ORDER BY id", (run_id,), many=True)
    latest: dict[str, dict[str, Any]] = {}
    for r in rows:
        latest[f"{r['channel']}:{r['method']}"] = r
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
    unver = [h for h in hits if h["outcome"] == "unverified"]
    skipped = [h for h in hits if h["outcome"] == "skipped"]
    return {
        "channel_hits": by_ch,
        "candidates": len(companies),
        "new": len({h["lead_id"] for h in hits if h["outcome"] == "new"}),
        "existing": len({h["lead_id"] for h in hits if h["outcome"] == "existing"}),
        "pending_review": sum(1 for h in hits if h["outcome"] == "pending_review"),
        "unverified": len(unver), "unverified_reasons": reasons(unver, "verify_reason"),
        "skipped": len(skipped), "skipped_reasons": reasons(skipped, "outcome_reason"),
        "irrelevant": sum(1 for h in hits if h["outcome"] == "irrelevant"),
        "channels": {k: {"status": v["status"], "hits": v["hit_count"], "error": v["error"], "attempt": v["attempt"]} for k, v in latest.items()},
        "failed_channels": [k for k, v in latest.items() if v["status"] in FAILED],
    }


async def execute(run_id: int, only: list[int] | None = None) -> None:
    if run_id in _active:
        return
    _active.add(run_id)
    stop = asyncio.Event()
    try:
        async with _sem:
            run = _q("SELECT * FROM lead_discovery_runs WHERE id=%s", (run_id,), one=True)
            if not run or not run["config_json"].get("market"):
                return
            _q("UPDATE lead_discovery_runs SET status='running', heartbeat_at=NOW() WHERE id=%s", (run_id,))
            hb = asyncio.create_task(_heartbeat(run_id, stop))
            crs = _q("SELECT * FROM discovery_channel_runs WHERE run_id=%s ORDER BY id", (run_id,), many=True)
            todo = [c for c in crs if (c["id"] in only if only else c["status"] in ("queued", "running", "interrupted"))]
            await asyncio.gather(*[_run_channel(run, c) for c in todo])
            await _process_hits(run, Verifier(run, _sample_ctx(run["config_json"]).transport))
            await _finish(run)
            stop.set()
            await hb
    except Exception as exc:
        _q("UPDATE lead_discovery_runs SET status='failed', error=%s, finished_at=NOW() WHERE id=%s", (str(exc)[:240], run_id))
        await event(run_id, "run_failed", f"运行失败：{str(exc)[:180]}")
    finally:
        stop.set()
        _active.discard(run_id)


async def _finish(run: dict[str, Any]) -> None:
    st = compute_stats(run["id"])
    chans = st["channels"].values()
    ok = [c for c in chans if c["status"] in ("ok", "zero")]
    status = "done" if len(ok) == len(st["channels"]) else ("partial" if ok else "failed")
    details = _q("SELECT title AS name, verified_domain AS domain, outcome AS status, lead_id FROM discovery_hits WHERE run_id=%s ORDER BY id", (run["id"],), many=True)
    _q("""UPDATE lead_discovery_runs SET status=%s, stats_json=%s::jsonb, found_raw=%s, verified_sites=%s, created_leads=%s, skipped_duplicates=%s,
              details_json=%s::jsonb, error=%s, finished_at=NOW(), heartbeat_at=NOW() WHERE id=%s""",
       (status, json.dumps(st, ensure_ascii=False), sum(st["channel_hits"].values()),
        len({d["domain"] for d in details if d["domain"]}), st["new"], st["existing"], json.dumps(details, ensure_ascii=False, default=str),
        "；".join(f"{k}：{v['error']}" for k, v in st["channels"].items() if v["status"] in FAILED)[:240], run["id"]))
    if run.get("campaign_id"):
        _q("UPDATE lead_search_campaigns SET last_run_at = NOW() WHERE id = %s", (run["campaign_id"],))
    # 初筛：只用已保存的证据重新计分；首次达到阈值才自动建立深度背调任务（不再对每家新客户自动背调）
    from .rs_store import screen
    for lid in sorted({d["lead_id"] for d in details if d["status"] in ("new", "existing") and d["lead_id"]}):
        try:
            await screen(lid, "discovery", "system", run["id"])
        except Exception as exc:
            await event(run["id"], "run_failed", f"客户 #{lid} 初筛失败：{str(exc)[:120]}", lead_id=lid)
    word = {"done": "完成", "partial": "部分成功", "failed": "失败"}[status]
    await event(run["id"], "summary",
                f"汇总（{word}）：来源命中 {sum(st['channel_hits'].values())} 条 · 候选公司 {st['candidates']} 家 · 新增 {st['new']} 家 · 已有客户 {st['existing']} 家 · 待人工确认 {st['pending_review']} 条"
                + (f" · 失败渠道 {len(st['failed_channels'])} 个" if st["failed_channels"] else ""), payload=st)


async def retry_failed(run_id: int) -> list[int]:
    """New attempt rows only for channels whose latest attempt failed; finished channels are not re-run."""
    run = _q("SELECT * FROM lead_discovery_runs WHERE id=%s", (run_id,), one=True)
    if not run or run_id in _active:
        return []
    crs = _q("SELECT DISTINCT ON (channel, method) * FROM discovery_channel_runs WHERE run_id=%s ORDER BY channel, method, id DESC", (run_id,), many=True)
    new_ids = []
    for c in crs:
        if c["status"] in FAILED:
            row = _q("""INSERT INTO discovery_channel_runs (run_id, channel, method, provider, attempt, user_terms) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
                     (run_id, c["channel"], c["method"], c["provider"], c["attempt"] + 1, c["user_terms"]), one=True)
            new_ids.append(int(row["id"]))
            await event(run_id, "retry", f"仅重试失败渠道：{CHANNEL_ZH[c['channel']]}（第 {c['attempt'] + 1} 次）", c["channel"], int(row["id"]))
    if new_ids:
        asyncio.create_task(execute(run_id, only=new_ids))
    return new_ids


async def recover_after_restart() -> None:
    """Runs left queued/running by a restart are resumed: unfinished channels only, saved hits are kept."""
    stale = _q("SELECT id FROM lead_discovery_runs WHERE status IN ('queued','running') AND config_json ? 'market' ORDER BY id", many=True)
    for r in stale:
        _q("UPDATE discovery_channel_runs SET status='interrupted' WHERE run_id=%s AND status='running'", (r["id"],))
        await event(r["id"], "resume", "服务重启后恢复：只继续未完成的渠道，已保存的结果保留")
        asyncio.create_task(execute(r["id"]))
    # 旧版本留下的「运行中」记录没有足够信息恢复，标记失败而不是永远运行中
    _q("""UPDATE lead_discovery_runs SET status='failed', error='服务重启前未完成（旧版本记录，无法恢复）', finished_at=COALESCE(finished_at, NOW())
          WHERE status='running' AND NOT (config_json ? 'market')""")


async def watchdog() -> None:
    """A run whose heartbeat stopped for 15 minutes (and is not executing here) is marked failed."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)
    rows = _q("SELECT id FROM lead_discovery_runs WHERE status IN ('queued','running') AND heartbeat_at < %s", (cutoff,), many=True)
    for r in rows:
        if r["id"] not in _active:
            _q("UPDATE lead_discovery_runs SET status='failed', error='超过 15 分钟没有进展，已自动停止', finished_at=NOW() WHERE id=%s", (r["id"],))
            await event(r["id"], "run_failed", "超过 15 分钟没有进展，已自动停止（可点「仅重试失败渠道」）")
