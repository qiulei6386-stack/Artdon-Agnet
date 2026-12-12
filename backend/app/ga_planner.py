"""GPT Agent planner helpers: file grouping, rule planner, GPT planner, arg resolution & transport."""
import hashlib
import json
import re
from typing import Any
from .ga_llm import CapError, chat, mode_of, q
from .ga_tools import RUN, TOOLS

# 「生成 / 画 / 设计 … 图片、效果图、海报」这类出图请求（不含图表、流程图）
IMG_GEN = re.compile(r"(生成|画|做|出|设计|制作|渲染|创作|来一?张|给我一?张).{0,24}?(图片|效果图|照片|海报|插画|渲染图|示意图|壁纸|图)(?![表])"
                     r"|效果图|出图|配图|文生图|generate.{0,24}(image|picture|photo)|draw (a|an|me)\b", re.I)
IMG_NOT = re.compile(r"图表|流程图|架构图|思维导图|统计图|chart|diagram|提示词|prompt", re.I)


def wants_image(text: str) -> bool:
    return bool(IMG_GEN.search(text or "")) and not IMG_NOT.search(text or "")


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
    if wants_image(goal) and not files["image"]:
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
