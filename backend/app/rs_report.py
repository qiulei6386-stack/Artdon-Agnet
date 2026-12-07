"""Structured research report: built once, rendered to both the web view and the PDF.

Conclusions only come from facts with evidence ids. Purchase intent is "尚未证实" unless a source says so; revenue,
order volume, budgets and named contacts are never produced. Sales actions are written as suggestions.
"""
import json
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse
from .rs_rules import RULE_VERSION, _prod_zh, _role_zh, _sig_zh, extract_facts, months_ago
from .rs_store import lead_evidence, latest_screening, q, settings

REC = {"follow": "建议跟进", "verify": "先核验主体再跟进", "hold": "暂缓", "mismatch": "初筛可能误判（主体不符）"}
PITCH = {"track": "防眩导轨射灯 10–40W（零售、酒店重点照明）", "downlight": "嵌入式筒灯（办公、商业通道）", "magnetic": "48V 磁吸轨道系统（展厅陈列、灵活布光）"}
TYPE_ZH = {"site_page": "企业官网", "company_site": "搜索结果 · 官网", "trade_show": "展会目录", "association": "行业协会", "directory": "经销商名录",
           "youtube_video": "YouTube 视频", "youtube_channel": "YouTube 频道", "linkedin_company": "网页检索发现的 LinkedIn 企业页", "instagram_profile": "Instagram 商业主页"}
LEGAL = re.compile(r"\b(JSC|Joint Stock Company|Co\.?,? Ltd\.?|Company Limited|Sdn\.? Bhd\.?|Pte\.? Ltd\.?|PT|LLC|Corporation)\b", re.I)
BRANDS = re.compile(r"brands? (?:including|such as|:)\s*([A-Z][\w&\- ]+(?:,\s*[A-Z][\w&\- ]+)*(?:\s+and\s+[A-Z][\w&\-]+)?)")


def _host(u: str) -> str:
    return (urlparse(u).hostname or "").replace("www.", "")


def _core(name: str) -> str:
    return " ".join(w for w in re.sub(r"[^a-z0-9 ]", " ", LEGAL.sub(" ", name.lower())).split() if len(w) > 1)


def build(task: dict[str, Any], lead: dict[str, Any], stop: str, missing: list[dict[str, str]]) -> dict[str, Any]:
    ev = lead_evidence(lead["id"])
    facts = extract_facts(ev)
    now = datetime.now(timezone.utc)
    code = {e["id"]: f"E{i + 1}" for i, e in enumerate(ev)}
    by_id = {e["id"]: e for e in ev}
    scr = latest_screening(lead["id"])
    thr = int(settings()["threshold"])
    F = lambda k: [f for f in facts if f["kind"] == k]

    # —— 主体核实：域名、商号、地址交叉比对；同名企业只记录、不合并 ——
    conflicts, entity = [], []
    names = {e["title"] for e in ev if e["source_type"] == "site_page" and e["title"]}
    legal = sorted({m.group(0) for e in ev for m in LEGAL.finditer(e["body"]) if _core(lead["name"]) and _core(lead["name"]) in _core(e["body"][:400])})
    mismatch = bool(names) and not any(_core(lead["name"]).split()[0] in _core(n) for n in names if _core(lead["name"]))
    by_dist: dict[str, list[dict[str, Any]]] = {}
    for f in F("address"):
        if f.get("district"):
            by_dist.setdefault(f["district"], []).append(f)
    if len(by_dist) > 1:
        conflicts.append({"topic": "地址", "status": "待人工核验", "detail": "不同来源给出的地址不一致：" + "；".join(
            f"District {d}（{'、'.join(sorted({_host(by_id[i]['url']) for f in fs for i in f['evidence']}))}）" for d, fs in by_dist.items()),
            "options": [{"value": fs[0]["excerpt"], "evidence_ids": sorted({i for f in fs for i in f["evidence"]})} for d, fs in by_dist.items()]})
    same = q("""SELECT id, name, domain, country FROM crm_leads WHERE id<>%s AND lower(regexp_replace(name, '\\s+(JSC|Sdn Bhd|Co\\.?,? Ltd\\.?)$', '', 'i')) = %s""",
             (lead["id"], _core(lead["name"])), many=True)
    for s in same:
        entity.append({"label": "同名企业", "value": f"另有同名客户 #{s['id']} {s['name']}（{s['domain'] or '无官网'} · {s['country']}），官网域名不同，未合并", "evidence_ids": []})
    entity.insert(0, {"label": "官网域名", "value": lead["domain"] or "未核验", "evidence_ids": [e["id"] for e in ev if e["source_type"] == "site_page"][:1]})
    if legal:
        entity.append({"label": "法律实体写法", "value": "、".join(legal), "evidence_ids": [e["id"] for e in ev if LEGAL.search(e["body"])][:2]})
    brands = sorted({b.strip() for e in ev for m in BRANDS.finditer(e["body"]) for b in re.split(r",|\band\b", m.group(1)) if b.strip()})

    # —— 画像、产品匹配、信号 ——
    profile = list(entity)
    if F("role"):
        profile.append({"label": "业务角色", "value": "、".join(sorted({_role_zh(f["value"]) for f in F("role")})), "evidence_ids": sorted({i for f in F("role") for i in f["evidence"]})})
    if F("country"):
        profile.append({"label": "所在国家（核验）", "value": "、".join(sorted({f["value"] for f in F("country")})), "evidence_ids": sorted({i for f in F("country") for i in f["evidence"]})})
    if F("address"):
        profile.append({"label": "地址 / 展厅", "value": "；".join(sorted({f["excerpt"] for f in F("address")}))[:300], "evidence_ids": sorted({i for f in F("address") for i in f["evidence"]})})
    if F("coverage"):
        profile.append({"label": "覆盖地区", "value": F("coverage")[0]["excerpt"], "evidence_ids": F("coverage")[0]["evidence"]})
    if brands:
        profile.append({"label": "合作品牌", "value": "、".join(brands), "evidence_ids": [e["id"] for e in ev if BRANDS.search(e["body"])][:3]})
    contacts = sorted({m for e in ev if e["source_type"] == "site_page" for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+|\+\d[\d \-]{7,16}\d", e["body"])})
    if contacts:
        profile.append({"label": "公开业务联系方式", "value": "、".join(contacts[:4]), "evidence_ids": [e["id"] for e in ev if e["source_type"] == "site_page"][-1:]})
    product_fit = [{"product": _prod_zh(f["value"]), "need": f["excerpt"], "pitch": PITCH[f["value"]], "evidence_ids": f["evidence"]} for f in F("product")]
    signals = []
    for f in F("signal"):
        age = months_ago(f.get("event_date", ""), now)
        pub_age = months_ago((f.get("published_at") or "")[:7], now)
        repost = age is not None and age > 24 and pub_age is not None and pub_age <= 12
        reposts = len({_host(by_id[i]["url"]) for i in f["evidence"]})
        signals.append({"type": _sig_zh(f["signal"]), "text": f["excerpt"], "event_date": f.get("event_date") or "未写明", "published_at": f.get("published_at") or "未写明",
                        "fetched_at": min(by_id[i]["fetched_at"] for i in f["evidence"]).astimezone(timezone.utc).isoformat(), "age_months": round(age, 1) if age is not None else None,
                        "repost": repost, "copies": reposts, "evidence_ids": f["evidence"]})
    signals.sort(key=lambda s: s["age_months"] if s["age_months"] is not None else 999)

    # —— 证据充分度：独立出处按网站计；同一公告被转载只算一次 ——
    own_sent = {f["excerpts"][i] for f in facts for i in f["evidence"] if by_id[i]["source_type"] == "site_page"}
    hosts: dict[str, bool] = {}
    for f in facts:
        for i in f["evidence"]:
            h = _host(by_id[i]["url"])
            if h:  # 第三方页面只是转载官网原句时，不算独立出处
                hosts[h] = hosts.get(h, False) or by_id[i]["source_type"] == "site_page" or f["excerpts"][i] not in own_sent
    independent = sorted(h for h, ok in hosts.items() if ok)
    level = "strong" if len(independent) >= 3 else "medium" if len(independent) == 2 else "weak"
    if conflicts and level == "strong":
        level = "medium"
    strength = {"level": level, "label": {"strong": "充分", "medium": "一般", "weak": "薄弱"}[level], "independent_sources": independent,
                "reason": f"独立出处 {len(independent)} 个（{'、'.join(independent) or '无'}）" + ("；存在未解决的冲突，降一级" if conflicts else "")}

    role_ok = any(i["key"] == "role" and i["points"] >= 20 for i in (scr or {}).get("breakdown_json", []))
    market_bad = any(i["key"] == "market" and i["points"] == 0 and not i["unknown"] for i in (scr or {}).get("breakdown_json", []))
    if mismatch:
        rec, why = "mismatch", "官网标题与客户名称对不上，可能搜到的是同名或无关公司"
    elif conflicts:
        rec, why = "verify", "主体信息存在冲突（" + "、".join(c["topic"] for c in conflicts) + "），先核验再推进"
    elif market_bad or not role_ok or level == "weak":
        rec, why = "hold", "；".join(x for x in ["不在目标市场" if market_bad else "", "业务角色未证实" if not role_ok else "", "证据薄弱" if level == "weak" else ""] if x)
    else:
        rec, why = "follow", "角色、产品线与市场均有出处，证据" + strength["label"]
    score_v = scr["score"] if scr else None
    overturn = score_v is not None and score_v >= thr and rec != "follow"

    recent = [s for s in signals if s["age_months"] is not None and s["age_months"] <= 24 and not s["repost"]]
    show = next((s for s in recent if s["type"] == "新展厅开业"), None)
    expo = next((s for s in recent if s["type"] == "参加照明展" and s["age_months"] <= 12), None)
    if show and any(p["product"] == "磁吸系统" for p in product_fit):
        action = f"以展厅为切入：推荐 48V 磁吸轨道系统样品用于展厅陈列（依据：{show['text'][:60]}…，事件时间 {show['event_date']}）"
    elif expo:
        action = f"以其参展为切入：在 {expo['event_date']} 照明展前后约见并寄送导轨灯样品（依据：{expo['text'][:50]}…）"
    elif any(s["type"] == "完成商业项目" for s in recent):
        action = "以近期商业项目为切入，发送导轨射灯项目报价与同类项目案例"
    elif product_fit:
        action = f"发送{product_fit[0]['product']}与 OEM 能力介绍，约一次线上产品演示"
    else:
        action = "先发送产品目录，请对方说明主营品类"
    if conflicts:
        question = "请确认贵司目前的展厅 / 办公地址（不同来源出现不一致）"
    elif not brands:
        question = "目前在售的导轨灯、筒灯是哪些品牌？是否接受 OEM 贴牌？"
    else:
        question = f"目前代理的 {brands[0]} 等品牌之外，是否在寻找导轨灯 / 磁吸系统的补充供应商？"

    claims = [{"statement": f"业务角色为{_role_zh(f['value'])}", "kind": "fact", "status": "supported", "evidence": [{"id": i, "stance": "support"} for i in f["evidence"]]} for f in F("role")]
    claims += [{"statement": f"经营{_prod_zh(f['value'])}", "kind": "fact", "status": "supported", "evidence": [{"id": i, "stance": "support"} for i in f["evidence"]]} for f in F("product")]
    claims += [{"statement": f"地址：{c['options'][0]['value'][:60]}", "kind": "fact", "status": "contradicted",
                "evidence": [{"id": i, "stance": "support" if k == 0 else "contradict"} for k, o in enumerate(c["options"]) for i in o["evidence_ids"]]} for c in conflicts]
    claims.append({"statement": "有采购意向", "kind": "inference", "status": "insufficient", "evidence": [], "ai_basis": "没有来源提到询价、招标或采购计划：尚未证实"})
    if overturn:
        claims.append({"statement": f"初筛 {score_v} 分应跟进", "kind": "inference", "status": "contradicted", "evidence": [], "ai_basis": why})

    gaps = [{"question": "采购意向 / 预算", "status": "尚未证实（不推测）"}] + [{"question": m["source"], "status": "未能查询：" + m["reason"]} for m in missing]
    picks: list[int] = []
    notes: dict[int, str] = {}
    for label, group in (("业务角色", F("role")), ("产品线", F("product")), ("第三方印证", [f for f in facts if f["kind"] in ("signal", "address") and not f["own"]]), ("近期信号", F("signal"))):
        for f in group:
            i = next((i for i in f["evidence"] if i not in picks and (label != "第三方印证" or by_id[i]["source_type"] != "site_page")), None)
            if i:
                picks.append(i)
                notes[i] = f"{label}：{f['excerpts'].get(i) or f['excerpt']}"
                break
    events = q("SELECT kind, actor, source, message, created_at FROM research_events WHERE task_id=%s ORDER BY id", (task["id"],), many=True)
    return {
        "rule_version": RULE_VERSION, "task_id": task["id"], "generated_at": now.isoformat(), "stop_reason": stop, "sample": task["sample"],
        "company": {"lead_id": lead["id"], "name": lead["name"], "domain": lead["domain"], "target_market": " · ".join(x for x in (lead["country"], lead["city"]) if x)},
        "screening": {"score": score_v, "threshold": thr, "rule_version": scr["rule_version"] if scr else None, "items": scr["breakdown_json"] if scr else [],
                      "scored_at": scr["scored_at"].isoformat() if scr else None},
        "conclusion": {"recommendation": rec, "label": REC[rec], "reason": why, "overturns_screening": overturn},
        "evidence_strength": strength, "top_evidence": picks[:3], "top_notes": {str(k): v for k, v in notes.items()}, "next_action": {"text": action, "kind": "建议"}, "question": question,
        "profile": profile, "product_fit": product_fit, "signals": signals, "conflicts": conflicts, "gaps": gaps, "claims": claims,
        "timeline": [{"at": e["created_at"].astimezone(timezone.utc).isoformat(), "kind": e["kind"], "actor": e["actor"], "source": e["source"], "message": e["message"]} for e in events],
        "evidence": [{"id": e["id"], "code": code[e["id"]], "title": e["title"], "url": e["url"], "type": TYPE_ZH.get(e["source_type"], e["source_type"]),
                      "excerpt": e["excerpt"][:240], "published_at": e["published_at"] or "未写明", "fetched_at": e["fetched_at"].astimezone(timezone.utc).isoformat(), "origin": e["origin"],
                      "independent_key": e["independent_key"], "sample": e["sample"]} for e in ev],
    }


def diff(prev: dict[str, Any] | None, cur: dict[str, Any]) -> tuple[bool, list[str]]:
    if not prev:
        return True, ["首次生成"]
    out = []
    if prev["conclusion"]["recommendation"] != cur["conclusion"]["recommendation"]:
        out.append(f"结论：{prev['conclusion']['label']} → {cur['conclusion']['label']}")
    if prev["evidence_strength"]["level"] != cur["evidence_strength"]["level"]:
        out.append(f"证据充分度：{prev['evidence_strength']['label']} → {cur['evidence_strength']['label']}")
    if prev["screening"]["score"] != cur["screening"]["score"]:
        out.append(f"初筛分：{prev['screening']['score']} → {cur['screening']['score']}")
    pc, cc = {c["detail"] for c in prev["conflicts"]}, {c["detail"] for c in cur["conflicts"]}
    out += [f"新冲突：{c}" for c in cc - pc] + [f"冲突已消失：{c}" for c in pc - cc]
    ps, cs = {s["text"] for s in prev["signals"]}, {s["text"] for s in cur["signals"]}
    out += [f"新信号：{s[:80]}" for s in cs - ps]
    material = bool(out)
    added = len({e["url"] for e in cur["evidence"]} - {e["url"] for e in prev["evidence"]})
    if added:
        out.append(f"新增证据 {added} 条")
    return material, out or ["结论与证据没有变化"]


async def publish(r: Any, stop: str) -> None:
    """Save a new report version (published immediately), carry read marks over when nothing material changed, then try the PDF."""
    from .rs_engine import task_event
    lead = q("SELECT * FROM crm_leads WHERE id=%s", (r.lead["id"],), one=True)
    rep = build(r.t, lead, stop, r.missing)
    prev = q("SELECT * FROM research_reports WHERE lead_id=%s ORDER BY version DESC LIMIT 1", (lead["id"],), one=True)
    material, changes = diff(prev["report_json"] if prev else None, rep)
    version = (prev["version"] + 1) if prev else 1
    rep["version"], rep["changes"] = version, changes
    row = q("""INSERT INTO research_reports (lead_id, task_id, version, report_json, recommendation, evidence_strength, screening_score, pending_verify,
                                             changes_json, material_change, published_at)
               VALUES (%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s::jsonb,%s,NOW()) RETURNING id""",
            (lead["id"], r.t["id"], version, json.dumps(rep, ensure_ascii=False, default=str), rep["conclusion"]["recommendation"], rep["evidence_strength"]["level"],
             rep["screening"]["score"], bool(rep["conflicts"]) or rep["conclusion"]["recommendation"] == "mismatch", json.dumps(changes, ensure_ascii=False), material), one=True)
    if prev and not material:  # 没有新结论：已读过上一版的人不再收到未读提示
        q("INSERT INTO research_report_reads (username, report_id) SELECT username, %s FROM research_report_reads WHERE report_id=%s ON CONFLICT DO NOTHING", (row["id"], prev["id"]))
    await task_event(r.t["id"], lead["id"], "report_published", f"报告 v{version} 已发布：{rep['conclusion']['label']} · 证据{rep['evidence_strength']['label']}"
                     + ("（有新结论，重新提示未读）" if prev and material else ""), evidence_ids=rep["top_evidence"], payload={"report_id": row["id"]})
    from .rs_pdf import render_report_pdf
    await render_report_pdf(row["id"])
