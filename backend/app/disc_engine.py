"""Run executor for the lead-search agent: frozen config, per-channel runs, step-by-step persistence, events,
stats with fixed definitions, retry of failed channels only, and resume after a restart."""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from .crawler import normalize_domain
from .db import pool
from .disc_channels import ADAPTERS, METHODS, ChannelError, Ctx, plan_methods
from .disc_config import expand_cfg_for_round, summary_lines, user_terms
from .disc_hits import CHANNEL_ZH, FAILED, _ai_fit, _keep_evidence, _process_hits, _q, compute_stats, event  # noqa: F401
from .disc_verify import Verifier
from .gz_crm_index import load_gz_lookup, norm_company_name
_active: set[int] = set()
_sem = asyncio.Semaphore(3)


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


def _known_leads(country: str, run_id: int) -> tuple[set[str], dict[str, dict[str, Any]], dict[str, dict[str, Any]], tuple[str, ...], tuple[str, ...]]:
    """Return all known CRM/GZ/run domains, GZ lookup maps, and prioritized exclusion lists for search prompts."""
    ctry = (country or "").strip().lower()
    rows = _q("SELECT name, domain, country FROM crm_leads WHERE domain <> '' OR name <> '' ORDER BY id DESC", many=True) or []
    hrows = _q("SELECT verified_domain, claimed_website, url FROM discovery_hits WHERE run_id=%s AND outcome <> 'pending'", (run_id,), many=True) or []
    gz_dom_map, gz_name_map, gz_doms, gz_names = load_gz_lookup(country)
    all_doms: set[str] = set(gz_dom_map.keys())
    pri_doms, rest_doms, pri_names, rest_names = [], [], [], []
    seen_d, seen_n = set(), set()
    for hr in hrows:
        d = normalize_domain(hr.get("verified_domain") or hr.get("claimed_website") or hr.get("url") or "")
        if d:
            all_doms.add(d)
            if d not in seen_d:
                seen_d.add(d)
                pri_doms.append(d)
    for r in rows:
        same = bool(ctry) and (r.get("country") or "").strip().lower() == ctry
        d = normalize_domain(r.get("domain") or "")
        if d:
            all_doms.add(d)
            if d not in seen_d:
                seen_d.add(d)
                (pri_doms if same else rest_doms).append(d)
        nm = (r.get("name") or "").strip()
        if nm and nm.lower() not in seen_n:
            seen_n.add(nm.lower())
            (pri_names if same else rest_names).append(nm[:60])
    for d in gz_doms:
        if d not in seen_d:
            seen_d.add(d)
            pri_doms.append(d)
    for nm in gz_names:
        if nm.lower() not in seen_n:
            seen_n.add(nm.lower())
            pri_names.append(nm)
    return all_doms, gz_dom_map, gz_name_map, tuple((pri_doms + rest_doms)[:90]), tuple((pri_names + rest_names)[:65])


def _new_count(run_id: int) -> int:
    row = _q("SELECT COUNT(DISTINCT lead_id) AS n FROM discovery_hits WHERE run_id=%s AND outcome='new'", (run_id,), one=True)
    return int((row or {}).get("n") or 0)


async def _run_channel(run: dict[str, Any], cr: dict[str, Any], round_cfg: dict[str, Any] | None = None,
                       ctx: Ctx | None = None, known_doms: set[str] | None = None,
                       gz_dom_map: dict[str, dict[str, Any]] | None = None,
                       gz_name_map: dict[str, dict[str, Any]] | None = None) -> tuple[bool, int]:
    key = f"{cr['channel']}:{cr['method']}"
    label = METHODS[key]["label"]
    cfg = round_cfg or run["config_json"]
    cctx = ctx or _sample_ctx(cfg, cr["attempt"])
    _q("UPDATE discovery_channel_runs SET status='running', started_at=NOW(), error='' WHERE id=%s", (cr["id"],))
    await event(run["id"], "channel_start", f"{CHANNEL_ZH[cr['channel']]} 第 {cr['attempt']} 轮开始查询（{label}）", cr["channel"], cr["id"])
    try:
        res = await ADAPTERS[key](cfg, cctx)
    except ChannelError as exc:
        _q("UPDATE discovery_channel_runs SET status=%s, error=%s, finished_at=NOW() WHERE id=%s", (exc.status, str(exc)[:400], cr["id"]))
        await event(run["id"], "channel_error", f"{CHANNEL_ZH[cr['channel']]}：{exc}", cr["channel"], cr["id"], payload={"status": exc.status})
        return False, 0
    except Exception as exc:  # 未预料的错误也要落库，不能卡在「运行中」
        _q("UPDATE discovery_channel_runs SET status='failed', error=%s, finished_at=NOW() WHERE id=%s", (f"内部错误：{exc}"[:400], cr["id"]))
        await event(run["id"], "channel_error", f"{CHANNEL_ZH[cr['channel']]}：内部错误 {str(exc)[:160]}", cr["channel"], cr["id"], payload={"status": "failed"})
        return False, 0
    saved = 0
    local_deduped: set[str] = set()
    gz_filtered: dict[str, dict[str, Any]] = {}
    for h in res.hits:
        if not cctx.transport:
            cdom = normalize_domain(h.get("claimed_website") or h.get("url") or "")
            cname = norm_company_name(h.get("claimed_name") or h.get("title") or "")
            gz_hit, match_by = ((gz_dom_map or {}).get(cdom), "官网域名一致") if cdom and cdom in (gz_dom_map or {}) else ((gz_name_map or {}).get(cname), "公司名称一致")
            if gz_hit:
                own = gz_hit.get("owner_name") or "CRM"
                code = gz_hit.get("code") or gz_hit.get("name") or ""
                r_txt = f"广州 CRM 已有（{code} · 归属 {own} · {match_by}）"
                v_txt = f"命中广州 CRM 已有客户（{code} · 归属 {own}），已过滤不再抓取"
                rj = {"extra": h.get("extra") or {}, "gz_crm": {**gz_hit, "match_by": match_by}}
                _q("""INSERT INTO discovery_hits
                      (run_id, channel_run_id, channel, method, provider, source_kind, url, title, snippet, platform_id,
                       claimed_name, claimed_website, query_sent, verify_status, verify_reason, verified_domain, verified_url,
                       outcome, outcome_reason, review_json)
                      VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'verified',%s,%s,%s,'existing',%s,%s::jsonb)
                      ON CONFLICT (run_id, channel, method, url) DO NOTHING""",
                   (run["id"], cr["id"], cr["channel"], cr["method"], res.provider, h["source_kind"], h["url"],
                    h.get("title", ""), h.get("snippet", ""), h.get("platform_id", ""), h.get("claimed_name", ""),
                    h.get("claimed_website", ""), h.get("query_sent", ""), v_txt, cdom or gz_hit.get("domain", ""),
                    h.get("claimed_website") or h["url"], r_txt, json.dumps(rj, ensure_ascii=False)))
                gz_filtered[code or cdom or cname] = gz_hit
                continue
            if known_doms and cdom and cdom in known_doms:
                local_deduped.add(cdom)
                continue
        row = _q("""INSERT INTO discovery_hits (run_id, channel_run_id, channel, method, provider, source_kind, url, title, snippet, platform_id,
                                                claimed_name, claimed_website, query_sent, review_json)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT (run_id, channel, method, url) DO NOTHING RETURNING id""",
                 (run["id"], cr["id"], cr["channel"], cr["method"], res.provider, h["source_kind"], h["url"], h.get("title", ""), h.get("snippet", ""),
                  h.get("platform_id", ""), h.get("claimed_name", ""), h.get("claimed_website", ""), h.get("query_sent", ""),
                  json.dumps({"extra": h.get("extra") or {}}, ensure_ascii=False)), one=True)
        if row:
            saved += 1
    pre_n = len(local_deduped) + len(gz_filtered)
    status = "ok" if res.hits else "zero"
    _q("""UPDATE discovery_channel_runs SET status=%s, sent_queries=%s::jsonb, returned_queries=%s::jsonb, hit_count=%s, quota_used=%s, provider=%s, finished_at=NOW()
          WHERE id=%s""",
       (status, json.dumps(res.sent, ensure_ascii=False), json.dumps(res.returned, ensure_ascii=False) if res.returned is not None else None,
        len(res.hits), res.quota_used, res.provider, cr["id"]))
    await event(run["id"], "channel_result",
                f"{CHANNEL_ZH[cr['channel']]} 第 {cr['attempt']} 轮发出 {len(res.sent)} 条查询，命中 {len(res.hits)} 条"
                + (f"（已过滤 {len(gz_filtered)} 家广州CRM / 跳过 {len(local_deduped)} 家本地库）" if pre_n else "")
                + ("（成功但零结果）" if not res.hits else ""),
                cr["channel"], cr["id"], payload={"sent": res.sent, "returned": res.returned, "pre_deduped": pre_n, "gz_filtered": len(gz_filtered)})
    if gz_filtered:
        gz_lbls = ", ".join(f"{(g.get('name') or k)[:22]}({g.get('code') or ''})" for k, g in list(gz_filtered.items())[:5])
        more = " 等" if len(gz_filtered) > 5 else ""
        await event(run["id"], "gz_crm_filter",
                    f"广州 CRM 自动过滤并标注已有：{len(gz_filtered)} 家（{gz_lbls}{more}），不再重复抓取与背调",
                    cr["channel"], cr["id"])
    if local_deduped:
        sample_doms = ", ".join(sorted(local_deduped)[:6])
        more_txt = " 等" if len(local_deduped) > 6 else ""
        await event(run["id"], "pre_dedup",
                    f"{CHANNEL_ZH[cr['channel']]} 自动预排重：跳过 {len(local_deduped)} 家库内已有客户（{sample_doms}{more_txt}），不占本轮名额",
                    cr["channel"], cr["id"])
    return True, pre_n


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
            cfg = run["config_json"]
            min_new = int(cfg.get("min_new") or 0)
            target_new = int(cfg.get("target_new") or 8)
            max_rounds = int(cfg.get("max_rounds") or 3)
            is_sample = bool(cfg.get("sample"))
            verifier = Verifier(run, _sample_ctx(cfg).transport)
            crs = _q("SELECT * FROM discovery_channel_runs WHERE run_id=%s ORDER BY id", (run_id,), many=True)
            todo = [c for c in crs if (c["id"] in only if only else c["status"] in ("queued", "running", "interrupted"))]
            known_doms, gz_dom_map, gz_name_map, excl_doms, excl_names = (set(), {}, {}, (), ()) if is_sample else _known_leads(cfg["market"]["country"], run_id)
            ctx1 = _sample_ctx(cfg, 1) if is_sample else Ctx(exclude_domains=excl_doms, exclude_names=excl_names, need_new=target_new, round_no=1)
            res1 = await asyncio.gather(*[_run_channel(run, c, cfg, ctx1, known_doms, gz_dom_map, gz_name_map) for c in todo]) if todo else []
            any_ok = any(ok for ok, _ in res1)
            total_pre_deduped = sum(pd for _, pd in res1)
            rounds_used = 1
            await _process_hits(run, verifier)
            if not only and not is_sample and min_new > 0 and any_ok:
                while _new_count(run_id) < min_new and rounds_used < max_rounds:
                    cur_new = _new_count(run_id)
                    rounds_used += 1
                    rcfg, desc = expand_cfg_for_round(cfg, rounds_used)
                    await event(run_id, "round_expand", f"第 {rounds_used - 1} 轮净新增 {cur_new} 家，未达保底 {min_new} 家（上限 {target_new} 家）→ 自动启动{desc}")
                    known_doms, gz_dom_map, gz_name_map, excl_doms, excl_names = _known_leads(rcfg["market"]["country"], run_id)
                    dead = {f"{r['channel']}:{r['method']}" for r in (_q("SELECT channel, method FROM discovery_channel_runs WHERE run_id=%s AND status IN ('quota','unauthorized','not_configured')", (run_id,), many=True) or [])}
                    crs2 = []
                    for key in plan_methods(rcfg):
                        if key in dead:
                            continue
                        ch, method = key.split(":")
                        row = _q("""INSERT INTO discovery_channel_runs (run_id, channel, method, provider, attempt, user_terms)
                                    VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
                                 (run_id, ch, method, METHODS[key]["provider"], rounds_used, user_terms(rcfg)), one=True)
                        if row:
                            crs2.append(row)
                    if not crs2:
                        break
                    ctx_r = Ctx(exclude_domains=excl_doms, exclude_names=excl_names, need_new=max(1, target_new - cur_new), round_no=rounds_used)
                    res_r = await asyncio.gather(*[_run_channel(run, c, rcfg, ctx_r, known_doms, gz_dom_map, gz_name_map) for c in crs2])
                    total_pre_deduped += sum(pd for _, pd in res_r)
                    await _process_hits(run, verifier)
                    if not any(ok for ok, _ in res_r):
                        break
            await _finish(run, rounds_used=rounds_used, pre_deduped=total_pre_deduped)
            stop.set()
            await hb
    except Exception as exc:
        _q("UPDATE lead_discovery_runs SET status='failed', error=%s, finished_at=NOW() WHERE id=%s", (str(exc)[:240], run_id))
        await event(run_id, "run_failed", f"运行失败：{str(exc)[:180]}")
    finally:
        stop.set()
        _active.discard(run_id)


async def _finish(run: dict[str, Any], rounds_used: int = 1, pre_deduped: int = 0) -> None:
    cfg = run.get("config_json") or {}
    min_new = int(cfg.get("min_new") or 0)
    target_new = int(cfg.get("target_new") or 8)
    max_rounds = int(cfg.get("max_rounds") or 3)
    st = compute_stats(run["id"])
    st["min_new"] = min_new
    st["target_new"] = target_new
    st["rounds_used"] = rounds_used
    st["max_rounds"] = max_rounds
    st["pre_deduped"] = pre_deduped
    st["target_met"] = (st["new"] >= min_new) if min_new > 0 else True
    chans = st["channels"].values()
    ok = [c for c in chans if c["status"] in ("ok", "zero")]
    prior_ok = _q("SELECT 1 FROM discovery_channel_runs WHERE run_id=%s AND status IN ('ok','zero') LIMIT 1", (run["id"],), one=True)
    status = "done" if st["channels"] and len(ok) == len(st["channels"]) else ("partial" if (ok or prior_ok) else "failed")
    details = _q("SELECT title AS name, verified_domain AS domain, outcome AS status, lead_id FROM discovery_hits WHERE run_id=%s ORDER BY id", (run["id"],), many=True)
    grouped_err: dict[str, list[str]] = {}
    for k, v in st["channels"].items():
        if v["status"] in FAILED:
            grouped_err.setdefault(str(v["error"] or "失败"), []).append(CHANNEL_ZH.get(k.split(":")[0], k))
    err_summary = "；".join(f"{'/'.join(ch_names)}：{msg[:110]}" for msg, ch_names in grouped_err.items())[:240]
    _q("""UPDATE lead_discovery_runs SET status=%s, stats_json=%s::jsonb, found_raw=%s, verified_sites=%s, created_leads=%s, skipped_duplicates=%s,
              details_json=%s::jsonb, error=%s, finished_at=NOW(), heartbeat_at=NOW() WHERE id=%s""",
       (status, json.dumps(st, ensure_ascii=False), sum(st["channel_hits"].values()),
        len({d["domain"] for d in details if d["domain"]}), st["new"], st["existing"], json.dumps(details, ensure_ascii=False, default=str),
        err_summary, run["id"]))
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
    qnote = ""
    if min_new > 0:
        qnote = f" · 保底达标（{st['new']}/{min_new}~{target_new}）" if st["target_met"] else f" · 未达保底（实得 {st['new']}/{min_new}）"
    dedup_note = f" · 预排重 {pre_deduped} 家" if pre_deduped else ""
    rnd_note = f" · 共 {rounds_used} 轮" if rounds_used > 1 else ""
    await event(run["id"], "summary",
                f"汇总（{word}{qnote}{rnd_note}）：来源命中 {sum(st['channel_hits'].values())} 条 · 候选 {st['candidates']} 家 · 新增 {st['new']} 家 · 已有 {st['existing']} 家{dedup_note} · 待确认 {st['pending_review']} 条"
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
