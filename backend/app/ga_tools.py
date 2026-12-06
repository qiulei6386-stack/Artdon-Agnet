"""Server-registered tools for the GPT agent. The backend checks owner, task scope and arguments before each run;
results are real return values that the engine branches on. Web pages and file text are treated as input data only."""
import csv
import io
import json
import re
from typing import Any
from urllib.parse import urlparse
import httpx
from . import ga_files as F
from .ga_image import alpha_of, check_ai_cutout, check_cutout, remove_background, rgba_to_white, white_version
from .ga_llm import CapError, chat, config, image_part, image_request, mode_of, q, web_search
from .ga_writer import facts_from, locked_values, missing_locked, write

TOOLS: dict[str, dict[str, Any]] = {
    "read_file": {"label": "读取文件", "args": ["file_id"]},
    "analyze_image": {"label": "分析图片", "args": ["file_id"]},
    "remove_background": {"label": "去背（透明 PNG）", "args": ["file_id"]},
    "white_background": {"label": "白底版", "args": ["file_id", "cutout_step"]},
    "edit_image": {"label": "AI 改图 / 换背景", "args": ["file_id", "prompt"]},
    "generate_image": {"label": "AI 生成图片", "args": ["prompt"]},
    "upscale_image": {"label": "AI 超清放大 (3K HD)", "args": ["file_id"]},
    "web_search": {"label": "联网检索", "args": ["query"]},
    "fetch_page": {"label": "读取网页", "args": ["url"]},
    "verify_specs": {"label": "核对型号与参数", "args": []},
    "sheet_sum": {"label": "表格计算（数量 × 单价）", "args": ["file_id", "sheet"]},
    "write_text": {"label": "写稿", "args": ["kind"]},
    "make_docx": {"label": "生成 DOCX", "args": ["from_step"]},
    "check_deliverables": {"label": "交付前检查", "args": []},
}


class ToolFailed(Exception):
    def __init__(self, status: str, message: str, retryable: bool = True):
        super().__init__(message)
        self.status, self.retryable = status, retryable


class Ctx:
    def __init__(self, task: dict[str, Any], outputs: dict[str, dict[str, Any]], transport: Any = None):
        self.task, self.owner, self.outputs, self.transport = task, task["owner"], outputs, transport

    def file(self, fid: Any) -> dict[str, Any]:
        """Only the task's own inputs and the artifacts it produced are in scope."""
        try:
            row = F.get(self.owner, int(fid))
        except (PermissionError, ValueError, TypeError):
            raise ToolFailed("forbidden", f"文件 #{fid} 不在本任务范围内或无权访问", False)
        if int(fid) not in [int(x) for x in self.task["input_file_ids"]] and row.get("task_id") != self.task["id"]:
            raise ToolFailed("forbidden", f"文件 #{fid} 不在本任务范围内", False)
        return row

    def artifact(self, name: str, data: bytes, key: str, mime: str = "", parent: int | None = None, meta: dict | None = None) -> dict[str, Any]:
        return F.save(self.owner, name, data, "artifact", mime=mime, deliverable_key=key, parent=parent, task_id=self.task["id"], conv=self.task.get("conversation_id"), meta=meta)

    def text_of(self, step: str) -> str:
        return (self.outputs.get(step) or {}).get("text", "")


async def t_read_file(c: Ctx, a: dict) -> dict:
    row = c.file(a["file_id"])
    try:
        doc = F.read_document(row)
    except F.FileProblem as exc:
        raise ToolFailed("bad_file", str(exc), False)
    text = "\n".join(p["text"] for p in doc["parts"])
    return {"name": row["name"], "type": doc["type"], "refs": [p["ref"] for p in doc["parts"]], "text": text[:12000], "warnings": doc["warnings"],
            "facts": facts_from(text), "locked": locked_values(text), "sheets": list(doc["sheets"].keys()), "note": f"读取 {row['name']}：{len(doc['parts'])} 处（{', '.join(p['ref'] for p in doc['parts'][:4])}）"}


async def t_analyze_image(c: Ctx, a: dict) -> dict:
    row = c.file(a["file_id"])
    doc = F.read_document(row)
    out = {"name": row["name"], **doc.get("image", {}), "note": f"{row['name']}：{doc['image']['width']}×{doc['image']['height']}"}
    try:
        if mode_of("vision") == "real":
            res = await chat(c.owner, [{"role": "user", "content": [{"type": "text", "text": "Describe this product photo in one sentence: product type, background, any thin cables, labels or translucent parts."},
                                                                    image_part(F.data(row), row["mime"])]}], cap="vision", task=c.task["id"])
            out["vision"] = res["text"]
    except CapError as exc:
        out["vision_status"] = str(exc)
    return out


async def t_remove_background(c: Ctx, a: dict) -> dict:
    row = c.file(a["file_id"])
    raw = F.data(row)
    if not a.get("local_only"):
        try:
            if mode_of("image_edit") == "real":
                mdl = config("image_edit")["model"]
                png = await image_request(c.owner, "edit", "Remove the background completely, keeping only the main foreground subject intact with sharp natural edges on a transparent background.",
                                          image=raw, size="auto", bg="transparent", task=c.task["id"])
                chk = check_ai_cutout(png)
                if chk["ok"]:
                    art = c.artifact(row["name"].rsplit(".", 1)[0] + "-transparent.png", png, "cutout", "image/png", parent=row["id"], meta={"check": chk, "engine": f"OpenAI {mdl}"})
                    return {"file_id": art["id"], "check": chk, "note": f"AI 去背（{mdl}）：透明 {chk['transparent_pct']}%，尺寸 {chk['width']}×{chk['height']}", "files": [art["id"]]}
        except Exception:
            pass
    tol = float(a.get("tolerance", 16))
    png, _alpha, meta = remove_background(raw, tol_low=tol, tol_high=tol + 28)
    chk = check_cutout(raw, png)
    art = c.artifact(row["name"].rsplit(".", 1)[0] + "-transparent.png", png, "cutout", "image/png", parent=row["id"], meta={"check": chk, **meta, "engine": "本地前景蒙版（保留原像素）"})
    if not chk["ok"]:
        raise ToolFailed("quality", "去背检查未通过：" + "；".join(chk["problems"]), True)
    return {"file_id": art["id"], "check": chk, "note": f"透明 {chk['transparent_pct']}%，主体像素未改动，细线保留 {chk['dark_detail_kept_pct']}%", "files": [art["id"]]}


async def t_white_background(c: Ctx, a: dict) -> dict:
    orig = c.file(a["file_id"])
    cut_id = (c.outputs.get(a.get("cutout_step", "cutout")) or {}).get("file_id") or a.get("cutout_file_id")
    cut = c.file(cut_id)
    if str((cut.get("meta_json") or {}).get("engine") or "").startswith("OpenAI"):
        png, meta = rgba_to_white(F.data(cut))
    else:
        png, meta = white_version(F.data(orig), alpha_of(F.data(cut)), keep_shadow=bool(a.get("keep_shadow", True)))
    art = c.artifact(orig["name"].rsplit(".", 1)[0] + "-white.png", png, "white", "image/png", parent=cut["id"], meta=meta)
    return {"file_id": art["id"], "note": meta["note"] + "；引用上一张透明图，原图保留", "files": [art["id"]]}


async def t_edit_image(c: Ctx, a: dict) -> dict:
    row = c.file(a["file_id"])
    mdl = config("image_edit")["model"]
    png = await image_request(c.owner, "edit", a.get("prompt") or c.task["goal"], image=F.data(row), size="auto", bg="auto", task=c.task["id"])
    art = c.artifact(row["name"].rsplit(".", 1)[0] + "-edited.png", png, "image_edit", "image/png", parent=row["id"], meta={"engine": f"OpenAI {mdl}"})
    return {"file_id": art["id"], "note": f"AI 改图完成（{mdl}）", "files": [art["id"]]}


async def t_generate_image(c: Ctx, a: dict) -> dict:
    mdl = config("image_generate")["model"]
    png = await image_request(c.owner, "generate", a.get("prompt") or c.task["goal"], size="1024x1024", bg="auto", task=c.task["id"])
    art = c.artifact("generated-image.png", png, "image_gen", "image/png", meta={"engine": f"OpenAI {mdl}"})
    return {"file_id": art["id"], "note": f"AI 生成图片完成（{mdl}）", "files": [art["id"]]}


async def t_upscale_image(c: Ctx, a: dict) -> dict:
    from PIL import Image
    row = c.file(a["file_id"])
    raw = F.data(row)
    bg = "transparent" if Image.open(io.BytesIO(raw)).mode in ("RGBA", "LA") else "auto"
    mdl = config("image_edit")["model"]
    png = await image_request(c.owner, "edit", "Upscale to ultra-high-definition 3K clarity with sharp edges and preserve exact subject and transparency.",
                              image=raw, size="auto", bg=bg, quality="high", hd=True, task=c.task["id"])
    im = Image.open(io.BytesIO(png))
    art = c.artifact(row["name"].rsplit(".", 1)[0] + "-HD.png", png, "upscale", "image/png", parent=row["id"],
                     meta={"engine": f"OpenAI {mdl} (3K HD)", "width": im.width, "height": im.height, "hd": True})
    return {"file_id": art["id"], "note": f"AI 超清放大（{im.width}×{im.height} · {mdl}）", "files": [art["id"]]}


async def t_web_search(c: Ctx, a: dict) -> dict:
    try:
        res = await web_search(c.owner, a["query"], task=c.task["id"], transport=c.transport, timeout=float(a.get("timeout", 30)),
                               allowed_domains=a.get("allowed_domains"))
    except CapError as exc:
        raise ToolFailed(exc.status, str(exc), exc.status in ("timeout", "failed"))
    sources = res["citations"] + [s for s in res["sources"] if s["url"] not in {x["url"] for x in res["citations"]}]
    return {**res, "sources": sources, "note": f"检索「{a['query']}」：{len(res['citations'])} 条引用，{len(res['sources'])} 个来源"}


async def t_fetch_page(c: Ctx, a: dict) -> dict:
    url = a["url"]
    if urlparse(url).scheme not in ("http", "https"):
        raise ToolFailed("forbidden", "只能读取 http / https 网页", False)
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, transport=c.transport, headers={"User-Agent": "Mozilla/5.0 (ArtdonAgent)"}) as cl:
            r = await cl.get(url)
    except (httpx.TimeoutException, httpx.TransportError) as exc:
        raise ToolFailed("timeout", f"网页读取失败：{str(exc)[:100]}", True)
    if r.status_code >= 400:
        raise ToolFailed("http", f"网页返回 HTTP {r.status_code}", r.status_code >= 500)
    from .crawler import page_text
    title = (re.search(r"<title[^>]*>(.*?)</title>", r.text, re.I | re.S) or [None, url])[1].strip()
    return {"url": str(r.url), "title": title, "text": page_text(r.text)[:6000], "status": r.status_code, "note": f"读取网页：{title}"}


async def t_verify_specs(c: Ctx, a: dict) -> dict:
    facts = next((o["facts"] for o in c.outputs.values() if o.get("facts") and o["facts"].get("model")), {})
    page = next((o for o in c.outputs.values() if o.get("url") and o.get("text")), None)
    if not page:
        raise ToolFailed("missing_input", "没有可用的官网页面，外部核验待办", True)
    t = page["text"]
    base = (facts.get("model") or "").split("-")
    model_family = "-".join(base[:2]) if len(base) >= 2 else facts.get("model", "")
    rows = []
    for label, val in (("型号", model_family), ("功率", facts.get("power")), ("色温", facts.get("cct")), ("显色指数", facts.get("cri"))):
        if not val:
            continue
        hit = re.sub(r"\s", "", val).lower() in re.sub(r"\s", "", t).lower()
        rows.append({"field": label, "spec_sheet": val, "official": "一致" if hit else "官网未找到", "ok": hit})
    md = "# 官网核验\n\n" + "\n".join(f"- {r['field']}：规格书 {r['spec_sheet']} → 官网 {r['official']}" for r in rows) + f"\n\n来源：[{page['title']}]({page['url']})\n"
    art = c.artifact("verification.md", md.encode("utf-8"), "verify", "text/markdown")
    return {"rows": rows, "source": {"url": page["url"], "title": page["title"]}, "all_ok": all(r["ok"] for r in rows), "file_id": art["id"], "files": [art["id"]],
            "note": "官网核对：" + "；".join(f"{r['field']} {r['spec_sheet']} {r['official']}" for r in rows)}


async def t_sheet_sum(c: Ctx, a: dict) -> dict:
    row = c.file(a["file_id"])
    doc = F.read_document(row)
    sheet = a.get("sheet") or next(iter(doc["sheets"]), "")
    if sheet not in doc["sheets"]:
        raise ToolFailed("bad_input", f"{row['name']} 没有工作表「{sheet}」（有：{'、'.join(doc['sheets'])}）", False)
    rows = doc["sheets"][sheet]["rows"]
    head = [str(x or "").strip() for x in rows[0]]
    qi = next((i for i, h in enumerate(head) if re.search(r"qty|quantity|数量", h, re.I)), None)
    pi = next((i for i, h in enumerate(head) if re.search(r"unit\s*price|单价|price", h, re.I)), None)
    if qi is None or pi is None:
        raise ToolFailed("bad_input", f"工作表「{sheet}」里找不到数量列或单价列（表头：{head}）", False)
    cur = (re.search(r"\b(USD|EUR|CNY|RMB)\b", head[pi]) or [None, "未注明"])[1]
    col = lambda i: chr(65 + i)
    lines, total = [], 0.0
    for r_i, r in enumerate(rows[1:], start=2):
        if r[qi] in (None, "") or r[pi] in (None, ""):
            continue
        amt = float(r[qi]) * float(r[pi])
        total += amt
        lines.append({"row": r_i, "qty_cell": f"{col(qi)}{r_i}", "price_cell": f"{col(pi)}{r_i}", "qty": r[qi], "unit_price": r[pi], "amount": round(amt, 2)})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["row", "qty_cell", "price_cell", "qty", f"unit_price_{cur}", f"amount_{cur}"])
    for ln in lines:
        w.writerow([ln["row"], ln["qty_cell"], ln["price_cell"], ln["qty"], ln["unit_price"], ln["amount"]])
    w.writerow(["", "", "", "", "TOTAL", round(total, 2)])
    art = c.artifact(f"{row['name'].rsplit('.', 1)[0]}-{sheet}-total.csv", buf.getvalue().encode("utf-8-sig"), "sheet_calc", "text/csv", parent=row["id"])
    return {"sheet": sheet, "qty_col": head[qi], "price_col": head[pi], "currency": cur, "lines": lines, "total": round(total, 2), "file_id": art["id"], "files": [art["id"]],
            "note": f"工作表「{sheet}」：{len(lines)} 行，{head[qi]} × {head[pi]}，合计 {cur} {total:,.2f}"}


def _task_context_source(c: Ctx) -> str:
    """Gather grounded lead dossier, Artdon catalog, and pipeline summary when write_text runs without uploaded files."""
    parts: list[str] = []
    goal = str(c.task.get("goal") or "").strip()
    refs = c.task.get("record_refs") or []
    src_json = c.task.get("source_json") or {}
    lead_id = next((r.get("id") for r in refs if r.get("type") == "lead" and r.get("id")), None) or src_json.get("lead_id")
    if lead_id:
        lead = q("SELECT id, name, country, domain, email, phone, ai_note, research_json FROM crm_leads WHERE id=%s", (int(lead_id),), one=True)
        if lead:
            rj = lead.get("research_json") or {}
            parts.append("【客户档案】\n" + json.dumps({
                "name": lead["name"], "country": lead["country"], "domain": lead["domain"],
                "fit_score": rj.get("fit_score"), "summary": rj.get("executive_summary") or lead.get("ai_note"),
                "profile": rj.get("company_profile"), "opportunity": rj.get("artdon_opportunity"),
            }, ensure_ascii=False)[:3000])
    cat = q("SELECT name, slug, category, headline, url FROM product_catalog LIMIT 8", many=True) or []
    if cat:
        parts.append("【Artdon 官网产品库】\n" + "\n".join(f"- {x['name']} ({x['category'] or ''}) {x['headline'] or ''} {x['url'] or ''}".strip() for x in cat))
    if not lead_id or any(k in goal for k in ("简报", "汇总", "CRM", "跟进")):
        rows = q("SELECT name, country, status, research_status, in_crm, gz_sync_status, gz_customer_code FROM crm_leads ORDER BY id DESC LIMIT 10", many=True) or []
        if rows:
            parts.append("【最近客户推进】\n" + "\n".join(f"- {r['name']} ({r['country'] or ''}): research={r['research_status']}, in_crm={r['in_crm']}, gz={r['gz_customer_code'] or r['gz_sync_status']}" for r in rows))
    note = (c.task.get("constraints_json") or {}).get("note") or ""
    if goal:
        parts.append(f"【任务要求】\n{goal}" + (f"\n限制：{note}" if note else ""))
    return "\n\n".join(parts)


async def t_write_text(c: Ctx, a: dict) -> dict:
    source = "\n".join(c.text_of(s) for s in a.get("from", []) if c.text_of(s)) or a.get("source", "") or _task_context_source(c)
    if not source:
        raise ToolFailed("missing_input", "没有可写稿的材料（规格书或方案）", False)
    extra = ""
    ver = c.outputs.get("verify") or {}
    if ver.get("rows"):
        extra = ("Model and key specs were checked against the brand's official page: " + ver["source"]["url"]) if ver.get("all_ok") else "Some specs could not be matched on the official page; see verification notes."
    elif a.get("verify_pending"):
        extra = "External verification against the brand website is pending; values are taken from the supplied spec sheet."
    instr = a.get("instruction", "") or str(c.task.get("goal") or "")
    res = await write(c.owner, a["kind"], source, instruction=instr, extra=extra, task=c.task["id"])
    key = a.get("key", a["kind"])
    art = c.artifact(f"{key}.txt", res["text"].encode("utf-8"), key, "text/plain", meta={k: res[k] for k in ("missing", "removed_claims", "writer")})
    return {**res, "file_id": art["id"], "files": [art["id"]], "note": f"{res['writer']} 写出 {key}；锁定值缺失：{'无' if not res['missing'] else '、'.join(res['missing'])}"}


async def t_make_docx(c: Ctx, a: dict) -> dict:
    import docx
    src = c.outputs.get(a["from_step"]) or {}
    d = docx.Document()
    lines = (src.get("text") or "").split("\n")
    d.add_heading(lines[0][:120] if lines else "Proposal", 1)
    for ln in lines[1:]:
        if ln.strip():
            d.add_paragraph(ln.strip())
    buf = io.BytesIO()
    d.save(buf)
    art = c.artifact(f"{a.get('key', 'proposal')}.docx", buf.getvalue(), a.get("key", "proposal") + "_docx",
                     "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    return {"file_id": art["id"], "files": [art["id"]], "note": "生成 DOCX"}


async def t_check(c: Ctx, a: dict) -> dict:
    """Before delivery: transparent PNGs, files that open, sources with http(s) URLs, locked numbers unchanged."""
    import docx
    report, problems = [], []
    src_text = "\n".join(o.get("text", "") for k, o in c.outputs.items() if o.get("refs"))
    locked = locked_values(src_text)
    for k, o in c.outputs.items():
        fid = o.get("file_id")
        if not fid:
            continue
        row = F.get(c.owner, fid)
        raw = F.data(row)
        item = {"step": k, "file_id": fid, "name": row["name"]}
        try:
            if row["mime"] == "image/png" and row["deliverable_key"] == "cutout":
                eng = str((row.get("meta_json") or {}).get("engine") or "")
                if eng.startswith("OpenAI"):
                    chk = check_ai_cutout(raw)
                    item.update(ok=chk["ok"], detail=f"AI 去背透明 {chk['transparent_pct']}%（{eng}）")
                else:
                    orig = F.get(c.owner, row["parent_file_id"])
                    chk = check_cutout(F.data(orig), raw)
                    item.update(ok=chk["ok"], detail=f"透明 {chk['transparent_pct']}%，主体像素{'未改动' if chk['subject_pixels_unchanged'] else '被改动'}")
            elif row["mime"].startswith("image/"):
                from PIL import Image
                Image.open(io.BytesIO(raw)).verify()
                item.update(ok=True, detail="图片可打开")
            elif row["name"].endswith(".docx"):
                docx.Document(io.BytesIO(raw))
                item.update(ok=True, detail="DOCX 可打开")
            elif row["mime"].startswith("text/"):
                text = raw.decode("utf-8-sig")
                miss = missing_locked(locked, text) if row["deliverable_key"] in ("proposal_en", "whatsapp", "shorten3", "email") else []
                item.update(ok=not miss, detail="锁定的型号 / 参数 / 价格 / 交期均未改动" if not miss else f"缺少锁定值：{'、'.join(miss)}")
            else:
                item.update(ok=True, detail="文件存在")
        except Exception as exc:
            item.update(ok=False, detail=f"无法打开：{str(exc)[:80]}")
        report.append(item)
        if not item["ok"]:
            problems.append(f"{row['name']}：{item['detail']}")
    links = [s for o in c.outputs.values() for s in (o.get("sources") or [])]
    bad_links = [s["url"] for s in links if urlparse(s.get("url") or "").scheme not in ("http", "https")]
    return {"items": report, "links": len(links), "bad_links": bad_links, "problems": problems, "ok": not problems and not bad_links,
            "note": f"检查 {len(report)} 个产物、{len(links)} 个来源链接：" + ("全部通过" if not problems and not bad_links else "；".join(problems + bad_links))}


RUN = {"read_file": t_read_file, "analyze_image": t_analyze_image, "remove_background": t_remove_background, "white_background": t_white_background,
       "edit_image": t_edit_image, "generate_image": t_generate_image, "upscale_image": t_upscale_image,
       "web_search": t_web_search, "fetch_page": t_fetch_page, "verify_specs": t_verify_specs, "sheet_sum": t_sheet_sum, "write_text": t_write_text,
       "make_docx": t_make_docx, "check_deliverables": t_check}
