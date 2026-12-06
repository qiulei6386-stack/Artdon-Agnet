"""GPT agent task engine: plan -> bounded tool loop -> checks -> deliverables, persisted step by step.

Bounds per task: tool calls, wall time and retries. A failed tool is retried (if retryable), then an alternative path is
tried (e.g. search times out -> read the brand site from the spec sheet), then the task continues with what it has and
marks the gap. Done steps are never re-run, so resuming, repeated delivery or revising one item never pays twice.
"""
import asyncio
import hashlib
import json
import re
import time
from typing import Any
from .ga_llm import CapError, chat, mode_of, q, samples_on
from .ga_tools import RUN, TOOLS, Ctx, ToolFailed

BUDGET = {"max_tool_calls": 24, "max_seconds": 300, "retries": 2}
ACTIVE = ("queued", "running")
_active: set[int] = set()
_sem = asyncio.Semaphore(3)
DELIVERABLE_LABEL = {"cutout": "透明 PNG", "white": "白底版 PNG", "image_edit": "AI 改图", "image_gen": "AI 生成图", "upscale": "超清放大 PNG", "verify": "官网核验", "proposal_en": "英文方案", "proposal_docx": "方案 DOCX",
                     "whatsapp": "WhatsApp 草稿", "email": "正式邮件", "shorten3": "三句版", "sheet_calc": "表格计算 CSV"}


def ev(task_id: int, kind: str, message: str, step: str = "", tool: str = "", files: list | None = None, sources: list | None = None) -> None:
    q("INSERT INTO agent_events (task_id, step_key, kind, tool, message, file_ids, sources_json) VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)",
      (task_id, step, kind, tool, message[:600], json.dumps(files or []), json.dumps(sources or [], ensure_ascii=False)))


def _files_by_type(owner: str, ids: list[int]) -> dict[str, list[dict]]:
    rows = q("SELECT id, name, mime FROM agent_files WHERE owner=%s AND id = ANY(%s)", (owner, ids), many=True) if ids else []
    out: dict[str, list[dict]] = {"image": [], "doc": [], "sheet": []}
    for r in rows:
        n = r["name"].lower()
        out["image" if r["mime"].startswith("image/") else "sheet" if n.endswith((".xlsx", ".csv")) else "doc"].append(r)
    return out


def rule_plan(goal: str, files: dict[str, list[dict]]) -> list[dict[str, Any]]:
    """Deterministic planner used when no GPT is configured (and as a safe fallback). Labelled 'rule planner'."""
    g = goal.lower()
    has = lambda *ws: any(w in g for w in ws)
    steps: list[dict[str, Any]] = []
    reads = []
    for i, f in enumerate(files["doc"] + files["sheet"], 1):
        steps.append({"key": f"read{i}", "tool": "read_file", "args": {"file_id": f["id"]}, "deps": []})
        reads.append(f"read{i}")
    for i, f in enumerate(files["image"], 1):
        steps.append({"key": f"img{i}", "tool": "analyze_image", "args": {"file_id": f["id"]}, "deps": []})
        if has("去背", "背景", "抠图", "background", "透明", "cutout") and i == 1:
            steps.append({"key": "cutout", "tool": "remove_background", "args": {"file_id": f["id"]}, "deps": [f"img{i}"]})
            if has("白底", "white"):
                steps.append({"key": "white", "tool": "white_background", "args": {"file_id": f["id"], "cutout_step": "cutout", "keep_shadow": not has("不要阴影", "无阴影")}, "deps": ["cutout"]})
        elif has("改图", "修图", "换成", "场景图", "edit image") and i == 1:
            steps.append({"key": "image_edit", "tool": "edit_image", "args": {"file_id": f["id"], "prompt": goal}, "deps": [f"img{i}"]})
        elif has("放大", "高清", "超清", "变清晰", "清晰", "upscale", "hd") and i == 1:
            steps.append({"key": "upscale", "tool": "upscale_image", "args": {"file_id": f["id"]}, "deps": [f"img{i}"]})
    if has("生成图", "画一张", "配图", "generate image") and not files["image"]:
        steps.append({"key": "image_gen", "tool": "generate_image", "args": {"prompt": goal}, "deps": []})
    for f in files["sheet"]:
        if has("求和", "合计", "总额", "sum", "total", "乘"):
            m = re.search(r"[「“\"']([^」”\"']+)[」”\"']", goal)
            steps.append({"key": "sheet", "tool": "sheet_sum", "args": {"file_id": f["id"], "sheet": m.group(1) if m else ""}, "deps": []})
    if has("官网", "核对", "核实", "查证", "最新", "verify", "official", "查资料"):
        steps += [{"key": "search", "tool": "web_search", "args": {"query_from": reads}, "deps": reads, "soft": True},
                  {"key": "page", "tool": "fetch_page", "args": {"url_from": "search"}, "deps": ["search"], "soft": True, "alt": True},
                  {"key": "verify", "tool": "verify_specs", "args": {}, "deps": ["page"], "soft": True}]
    soft = ["verify"] if any(s["key"] == "verify" for s in steps) else []
    if has("方案", "卖点", "proposal", "润色", "英文"):
        steps += [{"key": "proposal_en", "tool": "write_text", "args": {"kind": "proposal_en", "from": reads, "key": "proposal_en"}, "deps": reads, "soft_deps": soft},
                  {"key": "proposal_docx", "tool": "make_docx", "args": {"from_step": "proposal_en", "key": "proposal"}, "deps": ["proposal_en"]}]
    for kind, words in (("whatsapp", ("whatsapp",)), ("email", ("邮件", "email")), ("shorten3", ("三句", "three sentences"))):
        if has(*words):
            steps.append({"key": kind, "tool": "write_text", "args": {"kind": kind, "from": reads, "key": kind}, "deps": reads, "soft_deps": soft})
    steps.append({"key": "check", "tool": "check_deliverables", "args": {}, "deps": [s["key"] for s in steps], "soft": True, "final": True})
    return steps


async def gpt_plan(task: dict[str, Any], files: dict[str, list[dict]]) -> list[dict[str, Any]] | None:
    """Ask the configured GPT for a plan in the same shape; any unknown tool or file falls back to the rule planner."""
    catalog = "\n".join(f"- {k}: {v['label']} args={v['args']}" for k, v in TOOLS.items())
    inputs = "\n".join(f"- #{f['id']} {f['name']} ({t})" for t, fs in files.items() for f in fs)
    try:
        res = await chat(task["owner"], [{"role": "system", "content": "Plan tool steps for a lighting-sales assistant. Answer ONLY a JSON array of "
                                          '{"key","tool","args","deps"}. Use only the listed tools and file ids. End with check_deliverables.'},
                                         {"role": "user", "content": f"Goal: {task['goal']}\nFiles:\n{inputs}\nTools:\n{catalog}"}], task=task["id"])
        plan = json.loads(re.search(r"\[[\s\S]*\]", res["text"]).group(0))
        ids = {f["id"] for fs in files.values() for f in fs}
        ok = all(s.get("tool") in RUN and all(int(v) in ids for k, v in (s.get("args") or {}).items() if k == "file_id") for s in plan)
        return plan if ok and plan else None
    except Exception:
        return None


def idem_of(owner: str, payload: dict[str, Any]) -> str:
    basis = json.dumps([owner, payload.get("goal"), sorted(payload.get("input_file_ids") or []), payload.get("source") or {}], sort_keys=True, ensure_ascii=False)
    return "auto:" + hashlib.sha1(basis.encode()).hexdigest()[:20]


async def create_task(owner: str, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    key = payload.get("idem_key") or idem_of(owner, payload)
    explicit = payload.pop("plan", None)
    row = q("""INSERT INTO agent_tasks (owner, goal, input_file_ids, record_refs, source_json, deliverables_json, constraints_json, conversation_id, message_id, parent_task_id, idem_key, budget_json)
               VALUES (%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s,%s,%s::jsonb)
               ON CONFLICT (owner, idem_key) WHERE idem_key IS NOT NULL DO NOTHING RETURNING *""",
            (owner, payload["goal"], json.dumps(payload.get("input_file_ids") or []), json.dumps(payload.get("record_refs") or [], ensure_ascii=False),
             json.dumps(payload.get("source") or {}, ensure_ascii=False), json.dumps(payload.get("deliverables") or []), json.dumps(payload.get("constraints") or {}, ensure_ascii=False),
             payload.get("conversation_id"), payload.get("message_id"), payload.get("parent_task_id"), key, json.dumps(BUDGET)), one=True)
    if not row:
        return q("SELECT * FROM agent_tasks WHERE owner=%s AND idem_key=%s", (owner, key), one=True), False
    if explicit:
        q("UPDATE agent_tasks SET plan_json=%s::jsonb, planner='追问（沿用上一任务的产物）' WHERE id=%s", (json.dumps(explicit, ensure_ascii=False), row["id"]))
        for s in explicit:
            q("INSERT INTO agent_steps (task_id, key, tool, args_json, depends_on) VALUES (%s,%s,%s,%s::jsonb,%s::jsonb) ON CONFLICT DO NOTHING",
              (row["id"], s["key"], s["tool"], json.dumps(s.get("args") or {}), json.dumps(s.get("deps") or [])))
    src = payload.get("source") or {}
    ev(row["id"], "created", f"收到任务（来源：{src.get('label') or src.get('kind') or '直接派单'}）：{payload['goal'][:200]}")
    asyncio.create_task(execute(row["id"]))
    return row, True


def _resolve(step: dict[str, Any], outputs: dict[str, dict], task: dict[str, Any]) -> dict[str, Any]:
    a = dict(step.get("args") or {})
    facts = next((o["facts"] for o in outputs.values() if o.get("facts") and o["facts"].get("model")), {})
    if "query_from" in a:
        fam = "-".join((facts.get("model") or "").split("-")[:2])
        a = {"query": f"{facts.get('brand', '')} {fam} official product page specifications".strip(), "timeout": 20}
        if facts.get("site"):
            a["allowed_domains"] = [facts["site"].replace("www.", "")]
    if "url_from" in a:
        srcs = (outputs.get(a.pop("url_from")) or {}).get("sources") or []
        site = (facts.get("site") or "").replace("www.", "")
        url = next((s["url"] for s in srcs if site and site in (s.get("url") or "")), srcs[0]["url"] if srcs else "")
        a["url"] = url or (f"https://{facts['site']}" if facts.get("site") else "")
        a["_alt_url"] = f"https://{facts['site']}/products/{(facts.get('model') or '').lower().split('-3k')[0]}" if facts.get("site") else ""
    if step["tool"] == "write_text" and not (outputs.get("verify") or {}).get("rows") and step.get("soft_deps"):
        a["verify_pending"] = True
    return a


def _transport() -> Any:
    try:
        if mode_of("web_search") == "sample":
            from .ga_samples import search_transport
            return search_transport()
    except CapError:
        return None
    return None


async def execute(task_id: int) -> None:
    if task_id in _active:
        return
    _active.add(task_id)
    try:
        async with _sem:
            await _run(task_id)
    except Exception as exc:
        q("UPDATE agent_tasks SET status='failed', error=%s, finished_at=NOW() WHERE id=%s", (str(exc)[:300], task_id))
        ev(task_id, "failed", f"任务出错：{str(exc)[:200]}（已完成的步骤与产物已保存）")
    finally:
        _active.discard(task_id)


async def _run(task_id: int) -> None:
    t = q("SELECT * FROM agent_tasks WHERE id=%s", (task_id,), one=True)
    if not t or t["status"] not in ACTIVE:
        return
    q("UPDATE agent_tasks SET status='running', started_at=COALESCE(started_at, NOW()), heartbeat_at=NOW() WHERE id=%s", (task_id,))
    files = _files_by_type(t["owner"], [int(x) for x in t["input_file_ids"]])
    if not t["plan_json"]:
        plan, planner = None, "规则规划器（未配置 GPT 时使用）"
        try:
            if mode_of("text") == "real":
                plan = await gpt_plan(t, files)
                planner = "GPT 规划" if plan else "规则规划器（GPT 规划无效，已回退）"
        except CapError:
            pass
        plan = plan or rule_plan(t["goal"], files)
        if len(plan) <= 1 and not files["image"] and not files["doc"] and not files["sheet"]:
            q("UPDATE agent_tasks SET status='needs_input', question=%s WHERE id=%s", ("请上传要处理的文件，或说明要我做什么（去背 / 润色 / 写 WhatsApp / 查官网）", task_id))
            ev(task_id, "needs_input", "缺少材料：等待补充文件或说明")
            return
        q("UPDATE agent_tasks SET plan_json=%s::jsonb, planner=%s WHERE id=%s", (json.dumps(plan, ensure_ascii=False), planner, task_id))
        for s in plan:
            q("INSERT INTO agent_steps (task_id, key, tool, args_json, depends_on) VALUES (%s,%s,%s,%s::jsonb,%s::jsonb) ON CONFLICT DO NOTHING",
              (task_id, s["key"], s["tool"], json.dumps(s.get("args") or {}), json.dumps(s.get("deps") or [])))
        ev(task_id, "planned", f"{planner}：{' → '.join(TOOLS[s['tool']]['label'] for s in plan)}")
        t["plan_json"] = plan
    await _loop(t)


async def _loop(t: dict[str, Any]) -> None:
    task_id, t0 = t["id"], time.time()
    steps = {s["key"]: s for s in q("SELECT * FROM agent_steps WHERE task_id=%s ORDER BY id", (task_id,), many=True)}
    outputs = {k: s["output_json"] for k, s in steps.items() if s["status"] == "done"}
    ctx = Ctx(t, outputs, _transport())
    calls = t["tool_calls"]
    for p in t["plan_json"]:
        s = steps[p["key"]]
        if s["status"] in ("done",):
            continue
        cur = q("SELECT cancel_requested FROM agent_tasks WHERE id=%s", (task_id,), one=True)
        if cur["cancel_requested"]:
            q("UPDATE agent_tasks SET status='cancelled', finished_at=NOW() WHERE id=%s", (task_id,))
            ev(task_id, "cancelled", "已按用户要求取消；已完成的产物保留")
            return
        hard = [d for d in p.get("deps", []) if steps[d]["status"] != "done" and not (steps[d] and next((x for x in t["plan_json"] if x["key"] == d), {}).get("soft"))]
        if hard and not p.get("final"):
            q("UPDATE agent_steps SET status='skipped', error=%s WHERE id=%s", (f"前置步骤未完成：{'、'.join(hard)}", s["id"]))
            ev(task_id, "skipped", f"跳过 {TOOLS[p['tool']]['label']}：前置步骤 {'、'.join(hard)} 未完成", p["key"], p["tool"])
            continue
        if any(steps[d]["status"] in ("failed", "skipped") for d in p.get("deps", [])) and p.get("soft") and not p.get("final") and p["tool"] != "fetch_page":
            q("UPDATE agent_steps SET status='skipped', error='前置检索未成功' WHERE id=%s", (s["id"],))
            ev(task_id, "skipped", f"跳过 {TOOLS[p['tool']]['label']}：前置检索未成功，外部核验待办", p["key"], p["tool"])
            continue
        args = _resolve(p, outputs, t)
        ok = False
        for attempt in range(1, BUDGET["retries"] + 2):
            if calls >= BUDGET["max_tool_calls"] or time.time() - t0 > BUDGET["max_seconds"]:
                ev(task_id, "budget", "达到本任务的工具次数或时长上限，停止并交付已完成部分")
                break
            calls += 1
            q("UPDATE agent_steps SET status='running', attempt=%s, started_at=NOW(), args_json=%s::jsonb WHERE id=%s",
              (attempt, json.dumps({k: v for k, v in args.items() if not k.startswith("_")}, ensure_ascii=False), s["id"]))
            q("UPDATE agent_tasks SET tool_calls=%s, heartbeat_at=NOW() WHERE id=%s", (calls, task_id))
            ev(task_id, "tool_start", f"开始 {TOOLS[p['tool']]['label']}" + (f"（第 {attempt} 次）" if attempt > 1 else ""), p["key"], p["tool"])
            try:
                out = await RUN[p["tool"]](ctx, {k: v for k, v in args.items() if not k.startswith("_")})
                outputs[p["key"]] = out
                q("UPDATE agent_steps SET status='done', output_json=%s::jsonb, output_file_ids=%s::jsonb, error='', finished_at=NOW() WHERE id=%s",
                  (json.dumps(out, ensure_ascii=False, default=str), json.dumps(out.get("files") or []), s["id"]))
                ev(task_id, "tool_done", out.get("note") or "完成", p["key"], p["tool"], out.get("files"), out.get("sources"))
                ok = True
                break
            except ToolFailed as exc:
                ev(task_id, "tool_error", f"{TOOLS[p['tool']]['label']}失败：{exc}", p["key"], p["tool"])
                if p["tool"] == "remove_background" and exc.status == "quality":
                    args["tolerance"] = 22 if attempt == 1 else 10
                    continue
                if p["tool"] == "fetch_page" and args.get("_alt_url") and args["url"] != args["_alt_url"]:
                    args["url"] = args["_alt_url"]
                    ev(task_id, "alt_path", f"换路径：直接读取规格书里的品牌官网 {args['url']}", p["key"], p["tool"])
                    continue
                if not exc.retryable:
                    break
        if not ok:
            if p["tool"] == "fetch_page" and not args.get("url") and args.get("_alt_url"):
                pass
            q("UPDATE agent_steps SET status='failed', error=%s, finished_at=NOW() WHERE id=%s", ("见时间线", s["id"]))
        steps[p["key"]] = q("SELECT * FROM agent_steps WHERE id=%s", (s["id"],), one=True)
    await finalize(task_id)


async def finalize(task_id: int) -> None:
    t = q("SELECT * FROM agent_tasks WHERE id=%s", (task_id,), one=True)
    steps = q("SELECT * FROM agent_steps WHERE task_id=%s ORDER BY id", (task_id,), many=True)
    by = {s["key"]: s for s in steps}
    deliv = []
    for s in steps:
        key = s["key"]
        if key not in DELIVERABLE_LABEL:
            continue
        files = s["output_json"].get("files") or []
        deliv.append({"key": key, "label": DELIVERABLE_LABEL[key], "status": "ok" if s["status"] == "done" else "pending" if s["status"] in ("failed", "skipped") else s["status"],
                      "file_ids": files, "note": s["output_json"].get("note") or s["error"]})
    gaps = [f"{d['label']}：待办（{d['note']}）" for d in deliv if d["status"] != "ok"]
    if "verify" in by and by["verify"]["status"] != "done":
        gaps.append("外部核验：联网检索或官网读取未成功，方案中的参数暂以规格书为准")
    elif "search" in by and by["search"]["status"] != "done":
        gaps.append("联网检索未成功（已改为直接读取品牌官网完成核验）")
    gaps = list(dict.fromkeys(gaps))
    sources = [x for s in steps for x in (s["output_json"].get("sources") or [])]
    if by.get("verify", {}).get("status") == "done":
        sources.append(by["verify"]["output_json"]["source"])
    pending = [x for s in steps for x in (s["output_json"].get("missing") or [])] + [x for s in steps for x in (s["output_json"].get("removed_claims") or [])]
    okc = sum(d["status"] == "ok" for d in deliv)
    status = "succeeded" if deliv and okc == len(deliv) and not gaps else "partial" if okc else "failed"
    summary = f"交付 {okc}/{len(deliv)} 项" + (f"；待办：{'；'.join(gaps)}" if gaps else "")
    result = {"summary": summary, "deliverables": deliv, "sources": list({s['url']: s for s in sources if s.get('url')}.values()), "to_verify": pending, "gaps": gaps}
    q("UPDATE agent_tasks SET status=%s, summary=%s, result_json=%s::jsonb, finished_at=NOW(), heartbeat_at=NOW() WHERE id=%s",
      (status, summary, json.dumps(result, ensure_ascii=False, default=str), task_id))
    ev(task_id, "finished", {"succeeded": "全部完成", "partial": "部分完成", "failed": "失败"}[status] + "：" + summary)


async def retry_missing(task_id: int) -> list[str]:
    """Re-run only failed / skipped steps (and the final check); done steps and their files stay as they are."""
    rows = q("SELECT key, status, args_json FROM agent_steps WHERE task_id=%s ORDER BY id", (task_id,), many=True)
    redo = [s["key"] for s in rows if s["status"] in ("failed", "skipped") or s["key"] == "check"]
    if "verify" in redo:  # 相关步骤：先前因核验未完成而注明「待核验」的稿件，核验补齐后重写一版（新版本，旧版本保留）
        redo += [s["key"] for s in rows if s["args_json"].get("verify_pending") and s["key"] not in redo]
        if "proposal_en" in redo and any(s["key"] == "proposal_docx" for s in rows) and "proposal_docx" not in redo:
            redo.append("proposal_docx")
    if not redo:
        return []
    q("UPDATE agent_steps SET status='pending', error='' WHERE task_id=%s AND key = ANY(%s)", (task_id, redo))
    q("UPDATE agent_tasks SET status='queued', finished_at=NULL WHERE id=%s", (task_id,))
    ev(task_id, "retry", "只补跑缺失步骤：" + "、".join(redo))
    asyncio.create_task(execute(task_id))
    return redo


async def revise(task_id: int, key: str, instruction: str) -> dict[str, Any]:
    """Change exactly one deliverable: re-run its step with the instruction; other deliverables keep their versions."""
    t = q("SELECT * FROM agent_tasks WHERE id=%s", (task_id,), one=True)
    step = q("SELECT * FROM agent_steps WHERE task_id=%s AND key=%s", (task_id, key), one=True)
    if not step or step["status"] != "done":
        raise ValueError("只能修改已经完成的交付物")
    outs = {s["key"]: s["output_json"] for s in q("SELECT key, output_json FROM agent_steps WHERE task_id=%s AND status='done'", (task_id,), many=True)}
    ctx = Ctx(t, outs, _transport())
    args = {**step["args_json"], "instruction": instruction}
    if step["tool"] == "write_text":
        args["from"] = [k for k, o in outs.items() if o.get("refs")]
    if step["tool"] == "white_background" and re.search(r"不要阴影|无阴影|no shadow", instruction):
        args["keep_shadow"] = False
    ev(task_id, "revise", f"只修改「{DELIVERABLE_LABEL.get(key, key)}」：{instruction}", key, step["tool"])
    out = await RUN[step["tool"]](ctx, args)
    q("UPDATE agent_steps SET output_json=%s::jsonb, output_file_ids=%s::jsonb, finished_at=NOW() WHERE id=%s",
      (json.dumps(out, ensure_ascii=False, default=str), json.dumps(out.get("files") or []), step["id"]))
    ev(task_id, "tool_done", "修改完成（新版本）：" + (out.get("note") or ""), key, step["tool"], out.get("files"))
    await finalize(task_id)
    return out


async def recover_after_restart() -> None:
    for r in q("SELECT id FROM agent_tasks WHERE status IN ('queued','running')", many=True):
        q("UPDATE agent_steps SET status='pending' WHERE task_id=%s AND status='running'", (r["id"],))
        q("UPDATE agent_tasks SET status='queued' WHERE id=%s", (r["id"],))
        ev(r["id"], "resumed", "服务重启后恢复：已完成的步骤不重做")
        asyncio.create_task(execute(r["id"]))
