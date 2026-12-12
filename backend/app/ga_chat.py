"""Conversation turns for the GPT agent. A turn becomes one of:
  chat        plain answer (streamed) from the configured GPT, with history, summary and attached images / file text;
  web_search  Responses API search with clickable citations (never creates customers);
  writing     润色 / 沟通 / 追问改写 with locked values taken from the original document;
  task        tool work (去背 / 读表求和 / 查官网 / 复合目标) run by the task engine, tracked by task id.
Each reply says which of these produced it."""
import asyncio
import re
from typing import Any, AsyncIterator
from . import ga_files as F
from .ga_engine import create_task
from .ga_llm import CapError, chat, chat_stream, image_part, mode_of, q, web_search
from .ga_planner import wants_image
from .ga_writer import write
from . import ga_llm_stream as S

TOOL_WORDS = r"去背|抠图|透明|背景|白底|求和|合计|总额|乘以?单价|官网|核对|核实|规格书.*方案|background|cutout"
IMG_EDIT = r"改图|修图|换成|换背景|场景图|改成|放大|高清|超清|变清晰"
IMG_AGAIN = r"要(的是)?(一张)?图|直接出图|不要代码|不是代码|给我图|发图|出图|再来一张|再生成|重新生成|换一张"
HISTORY = 30  # 带给模型的最近消息条数（更早的折叠成摘要）
SYSTEM = """You are GPT Agent, the AI assistant inside the Artdon AI Workflow Center (Soulighting / Artdon Lighting team). Today is {today} (Asia/Shanghai).
About the business: Artdon Lighting (artdonlighting.com) is a commercial LED lighting manufacturer — track spotlights, downlights, spotlights,
linear and decorative lighting — selling B2B to distributors, contractors, designers, hotels and retail projects worldwide. The team uses this
workspace to find customers, research them, write outreach, reply to inquiries and prepare quotations.
How to answer:
- Reply in the user's language (usually Chinese). Be direct and specific; structure longer answers with short headings, lists or tables (Markdown).
- Think through multi-step questions before answering. If a request is ambiguous, make a sensible assumption and say it, rather than refusing.
- Use the web_search tool for anything time-sensitive, for facts about a specific company, product, standard or regulation, or when unsure; cite sources.
- Use the generate_image tool whenever the user wants a picture (rendering, scene, poster, product visual), including follow-ups such as
  "重新生成", "再来一张", "亮一点"; keep all details from earlier messages in the prompt. Never answer an image request with SVG or code.
- Never invent prices, certifications, stock, lead times or customer facts; say what needs checking. Sending email/WhatsApp and writing to CRM
  are never done from this chat — drafts only.
- Background removal, white-background versions and image upscaling of uploaded photos are handled by the workspace tools (the user attaches a photo)."""
MODE_HINT = {"生图": "generate an image", "去背": "remove the background", "润色": "polish", "沟通": "customer communication", "查资料": "web research", "读文件": "read the files"}


def conv_of(owner: str, conv_id: int) -> dict[str, Any]:
    c = q("SELECT * FROM agent_conversations WHERE id=%s AND NOT deleted", (conv_id,), one=True)
    if not c or c["owner"] != owner:
        raise PermissionError("会话不存在或无权访问")
    return c


def history(conv_id: int) -> list[dict[str, Any]]:
    return q("SELECT * FROM agent_messages WHERE conversation_id=%s AND NOT superseded ORDER BY id", (conv_id,), many=True)


def last_doc_text(owner: str, conv_id: int) -> str:
    """Text of the most recent document in this conversation: locked values always come from the original."""
    for m in reversed(history(conv_id)):
        for fid in reversed(m["file_ids"] or []):
            try:
                row = F.get(owner, fid)
                if not row["mime"].startswith("image/"):
                    return "\n".join(p["text"] for p in F.read_document(row)["parts"])
            except (PermissionError, F.FileProblem):
                continue
    return ""


def last_task(conv_id: int) -> dict[str, Any] | None:
    return q("SELECT * FROM agent_tasks WHERE conversation_id=%s ORDER BY id DESC LIMIT 1", (conv_id,), one=True)


def image_goal(content: str, files: list[dict], conv_id: int, msg_id: int, mode: str = "auto") -> str:
    """出图请求的描述；追问（「我要的是图片」「再来一张」）沿用上一条出图请求的描述。不是出图请求时返回空。
    输入框工具菜单选了「生图」时，这条消息一定按出图处理。"""
    if any(f["mime"].startswith("image/") for f in files):
        return ""
    if mode == "生图" and content.strip():
        return content
    if wants_image(content) and not re.search(r"^(你)?(能|会|可以)(不能)?.{0,8}(吗|么|嘛)?[？?]?$", content.strip()):
        return content
    if re.search(IMG_AGAIN, content):
        prev = q("SELECT content FROM agent_messages WHERE conversation_id=%s AND role='user' AND id<%s AND NOT superseded ORDER BY id DESC LIMIT 4", (conv_id, msg_id), many=True)
        base = next((m["content"] for m in prev if wants_image(m["content"] or "")), "")
        return content if base else ""  # 前面的画面描述由生图工具结合整段对话补上
    return ""


def route(content: str, mode: str, files: list[dict], conv_id: int) -> str:
    text = content.lower()
    if any(f["mime"].startswith("image/") for f in files) and re.search(IMG_EDIT, content):
        return "task"
    if mode == "查资料" or (mode == "auto" and re.search(r"最新|latest|今天|news|官网资料", text) and not files):
        return "web_search"
    if mode == "去背" or re.search(TOOL_WORDS, content, re.I) and (files or re.search(r"白底|改白|阴影", content)):
        return "task"
    if any(f["name"].lower().endswith((".xlsx", ".csv")) for f in files) and re.search(r"求和|合计|sum|total|乘", content, re.I):
        return "task"
    if mode in ("润色", "沟通") or re.search(r"润色|改写|缩成|三句|whatsapp|邮件|英文客户版|polish|shorten", content, re.I):
        return "writing"
    return "chat"


async def _context(owner: str, c: dict[str, Any], files: list[dict]) -> list[dict[str, Any]]:
    prefs = q("SELECT * FROM agent_prefs WHERE owner=%s AND enabled", (owner,), one=True)
    sys = SYSTEM.format(today=__import__("datetime").datetime.now(__import__("zoneinfo").ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d"))
    if prefs:
        sys += f"\nUser preference (enabled by the user): tone={prefs['tone'] or 'default'}, language={prefs['language'] or 'same as user'}."
    msgs: list[dict[str, Any]] = [{"role": "system", "content": sys}]
    if c["summary"]:
        msgs.append({"role": "system", "content": "Summary of earlier conversation: " + c["summary"]})
    hist = history(c["id"])[-HISTORY:]
    tids = [m["task_id"] for m in hist if m.get("task_id")]
    prompts = {r["task_id"]: r["p"] for r in q("""SELECT task_id, output_json->>'prompt' AS p FROM agent_steps WHERE task_id = ANY(%s)
                                                  AND tool='generate_image' AND status='done'""", (tids,), many=True)} if tids else {}
    for m in hist:
        if m["status"] in ("done", "task") and m["content"]:
            extra = f"\n[Image generated with this prompt: {prompts[m['task_id']]}]" if prompts.get(m.get("task_id")) else ""
            msgs.append({"role": m["role"], "content": m["content"][:12000] + extra})
    parts: list[dict[str, Any]] = []
    for f in files:
        if f["mime"].startswith("image/"):
            parts.append(image_part(F.data(f), f["mime"]))
        else:
            try:
                doc = F.read_document(f)
                parts.append({"type": "text", "text": f"[File {f['name']}]\n" + "\n".join(f"({p['ref']}) {p['text']}" for p in doc["parts"])[:8000]})
            except F.FileProblem as exc:
                parts.append({"type": "text", "text": f"[File problem] {exc}"})
    if parts and msgs[-1]["role"] == "user":
        msgs[-1] = {"role": "user", "content": [{"type": "text", "text": msgs[-1]["content"]}] + parts}
    return msgs


async def turn(owner: str, conv_id: int, user_msg: dict[str, Any], assistant_id: int) -> AsyncIterator[dict[str, Any]]:
    """Runs one assistant reply and yields stream events: status / delta / done (all saved to the message row)."""
    c = conv_of(owner, conv_id)
    files = [F.get(owner, fid) for fid in user_msg["file_ids"] or []]
    try:
        smart = mode_of("text") == "real" and S.supports()  # GPT-6：模型自己决定联网 / 出图
    except CapError:
        smart = False
    mode = user_msg["mode"] or "auto"
    gen = image_goal(user_msg["content"] or "", files, conv_id, user_msg["id"], mode) if (mode == "生图" or not smart) else ""
    kind = "task" if gen else route(user_msg["content"], mode, files, conv_id)
    if smart and kind == "web_search" and mode != "查资料":
        kind = "chat"
    text, cites, note, task_id, status = "", [], "", None, "done"

    def save(**kw: Any) -> None:
        sets = ", ".join(f"{k}=%s" for k in kw)
        q(f"UPDATE agent_messages SET {sets} WHERE id=%s", (*kw.values(), assistant_id))

    try:
        if kind == "task":
            lt = last_task(conv_id)
            goal = user_msg["content"] or MODE_HINT.get(user_msg["mode"], "")
            payload: dict[str, Any] = {"goal": goal, "input_file_ids": [f["id"] for f in files], "conversation_id": conv_id, "message_id": assistant_id,
                                       "source": {"kind": "chat", "label": "聊天", "conversation_id": conv_id}, "idem_key": f"msg:{user_msg['id']}"}
            if gen:
                payload.update(goal=gen, planner="出图请求", plan=[{"key": "image_gen", "tool": "generate_image", "args": {"prompt": gen}, "deps": []},
                                                              {"key": "check", "tool": "check_deliverables", "args": {}, "deps": ["image_gen"], "soft": True, "final": True}])
            cut = None if gen else q("SELECT output_json FROM agent_steps WHERE task_id=%s AND key='cutout' AND status='done'", (lt["id"],), one=True) if lt and not files else None
            if cut and re.search(r"白底|改白|white", goal, re.I):
                orig = q("SELECT parent_file_id FROM agent_files WHERE id=%s", (cut["output_json"]["file_id"],), one=True)["parent_file_id"]
                payload.update(input_file_ids=[orig, cut["output_json"]["file_id"]], parent_task_id=lt["id"],
                               plan=[{"key": "white", "tool": "white_background", "args": {"file_id": orig, "cutout_file_id": cut["output_json"]["file_id"],
                                      "keep_shadow": not re.search(r"不要阴影|无阴影", goal)}, "deps": []},
                                     {"key": "check", "tool": "check_deliverables", "args": {}, "deps": ["white"], "soft": True, "final": True}])
            task, _ = await create_task(owner, payload)
            task_id = task["id"]
            yield {"type": "status", "text": f"已交给 GPT Agent 执行（任务 #{task_id}），进度见下方"}
            text, note = (f"正在生成图片（任务 #{task_id}），大约需要 20–60 秒，完成后图片会显示在下方。", "AI 生成图片") if gen else \
                (f"任务 #{task_id} 已开始：{goal[:120]}", "工具任务")
            status = "task"
        elif kind == "web_search":
            yield {"type": "status", "text": "正在联网检索…"}
            from .ga_engine import _transport
            res = await web_search(owner, user_msg["content"], conv=conv_id, transport=_transport())
            text, cites = res["text"], res["citations"] or [{"url": s["url"], "title": s["title"]} for s in res["sources"]]
            note = "联网检索（Responses web_search）" + ("·本地测试样例" if mode_of("web_search") == "sample" else "") + f" · 查询：{'、'.join(res['queries']) or user_msg['content']}"
            for i in range(0, len(text), 40):
                yield {"type": "delta", "text": text[i:i + 40]}
        elif kind == "writing":
            source = last_doc_text(owner, conv_id)
            prev = next((m["content"] for m in reversed(history(conv_id)) if m["role"] == "assistant" and m["status"] == "done" and m["content"]), "")
            content = user_msg["content"]
            k = "shorten3" if re.search(r"三句|three", content, re.I) else "whatsapp" if re.search(r"whatsapp", content, re.I) else "email" if re.search(r"邮件|email", content, re.I) \
                else "communication" if user_msg["mode"] == "沟通" else "proposal_en"
            if not source and not prev and not files:
                raise CapError("missing_input", "请先上传方案或粘贴要润色的文字")
            src = (source or prev) + ("\n" + "\n".join(p["text"] for f in files if not f["mime"].startswith("image/") for p in F.read_document(f)["parts"]) if files else "")
            if k == "communication":
                outs = [(lbl, await write(owner, kk, src, instruction=content, conv=conv_id)) for lbl, kk in (("正式邮件", "email"), ("简短消息", "whatsapp"), ("内部说明", "internal"))]
                text = "\n\n".join(f"【{lbl}】\n{o['text']}" for lbl, o in outs)
                res = outs[0][1]
            else:
                res = await write(owner, k, src, instruction=content, conv=conv_id)
                text = res["text"]
            extra = []
            if res["missing"]:
                extra.append("锁定值缺失：" + "、".join(res["missing"]))
            if res["removed_claims"]:
                extra.append("已删除无依据的承诺（待核实）：" + "、".join(res["removed_claims"]))
            text += ("\n\n—— " + "；".join(extra)) if extra else ""
            text += "\n\n（草稿：不会自动发送；发送与 CRM 写入请走原有审批流程）"
            note = f"写作 · {res['writer']} · 锁定值 {len(res['locked'])} 个"
            for i in range(0, len(text), 40):
                yield {"type": "delta", "text": text[i:i + 40]}
        else:
            m = mode_of("stream") if mode_of("text") == "real" else "sample"
            if m == "sample":
                text = ("【本地测试模型，不是 GPT 输出】网站尚未在本地配置 GPT 凭据，普通聊天无法生成真实回答。"
                        "可以使用去背、读表计算、查资料（样例）和锁定数值的润色模板；配置 API Key 后此处为 GPT 流式回答。")
                note = "本地测试模型"
                yield {"type": "delta", "text": text}
            else:
                msgs = await _context(owner, c, files)
                if smart:
                    async for ev in _smart(owner, conv_id, user_msg, assistant_id, msgs, files):
                        if ev["type"] == "result":
                            text, cites, note, task_id, status, kind = ev["text"], ev["cites"], ev["note"], ev["task_id"], ev["status"], ev["kind"]
                        else:
                            if ev["type"] == "delta":
                                text += ev["text"]
                            yield ev
                else:
                    note = "普通聊天（未使用外部搜索）"
                    async for d in chat_stream(owner, msgs, conv=conv_id):
                        if q("SELECT stop_requested FROM agent_messages WHERE id=%s", (assistant_id,), one=True)["stop_requested"]:
                            status = "stopped"
                            break
                        text += d
                        yield {"type": "delta", "text": d}
    except CapError as exc:
        status, text, note = "failed", f"没有完成：{exc}", "错误"
    except (PermissionError, F.FileProblem) as exc:
        status, text, note = "failed", f"没有完成：{exc}", "错误"
    if status == "failed":
        yield {"type": "delta", "text": text}
    save(content=text, status=status, citations_json=__import__("json").dumps(cites, ensure_ascii=False), model_note=note, task_id=task_id, source_kind=kind)
    q("UPDATE agent_conversations SET updated_at=NOW() WHERE id=%s", (conv_id,))
    await maybe_summarize(owner, conv_id)
    yield {"type": "done", "status": status, "task_id": task_id, "kind": kind, "note": note, "citations": cites}


async def _smart(owner: str, conv_id: int, user_msg: dict[str, Any], assistant_id: int, msgs: list[dict[str, Any]], files: list[dict]) -> AsyncIterator[dict[str, Any]]:
    """GPT-6 流式回复：模型可以自己联网检索（带出处）或调用生成图片（建出图任务）。"""
    text, final, stopped = "", {}, False
    async for ev in S.respond(owner, msgs, conv=conv_id, images=not any(f["mime"].startswith("image/") for f in files)):
        if ev["type"] == "final":
            final = ev
            break
        if q("SELECT stop_requested FROM agent_messages WHERE id=%s", (assistant_id,), one=True)["stop_requested"]:
            stopped = True
            break
        if ev["type"] == "delta":
            text += ev["text"]
        yield ev
    cites = final.get("citations") or [{"url": x["url"], "title": x["title"]} for x in final.get("sources") or []]
    cites = [{"url": x["url"], "title": x.get("title") or ""} for x in cites if x.get("url")]
    cites = list({x["url"]: x for x in cites}.values())
    model = final.get("model") or ""
    note = f"GPT 对话 · {model}" + (" · 已联网检索" if final.get("searched") else "")
    kind, task_id, status = ("web_search" if final.get("searched") else "chat"), None, ("stopped" if stopped else "done")
    call = next((x for x in final.get("calls") or [] if x["name"] == "generate_image" and (x["args"].get("prompt") or "").strip()), None)
    if call and not stopped:
        a = call["args"]
        size = {"landscape": "1536x1024", "portrait": "1024x1536", "square": "1024x1024"}.get(a.get("orientation") or "", "")
        args = {"prompt": a["prompt"][:4000], "final": True, **({"size": size} if size else {})}
        task, _ = await create_task(owner, {"goal": user_msg["content"] or a["prompt"][:200], "input_file_ids": [], "conversation_id": conv_id, "message_id": assistant_id,
                                            "source": {"kind": "chat", "label": "聊天", "conversation_id": conv_id}, "idem_key": f"msg:{user_msg['id']}",
                                            "planner": "GPT 判断需要出图", "plan": [{"key": "image_gen", "tool": "generate_image", "args": args, "deps": []},
                                            {"key": "check", "tool": "check_deliverables", "args": {}, "deps": ["image_gen"], "soft": True, "final": True}]})
        task_id, kind, status = task["id"], "task", "task"
        yield {"type": "status", "text": f"正在生成图片（任务 #{task_id}）"}
        text = (text + "\n\n" if text.strip() else "") + f"正在生成图片（任务 #{task_id}），大约需要 20–60 秒，完成后图片会显示在下方。"
        note = f"AI 生成图片 · 画面描述由 {model} 撰写"
    yield {"type": "result", "text": text, "cites": cites, "note": note, "task_id": task_id, "status": status, "kind": kind}


async def maybe_summarize(owner: str, conv_id: int, keep: int = HISTORY) -> None:
    """Long conversations: older turns are folded into a summary (sources and file versions stay attached to their messages)."""
    msgs = history(conv_id)
    if len(msgs) <= keep + 8:
        return
    old = msgs[:-keep]
    upto = old[-1]["id"]
    c = q("SELECT summary_upto FROM agent_conversations WHERE id=%s", (conv_id,), one=True)
    if c["summary_upto"] >= upto:
        return
    plain = "\n".join(f"{m['role']}: {m['content'][:300]}" for m in old)
    try:
        if mode_of("text") == "real":
            s = (await chat(owner, [{"role": "user", "content": "Summarize this conversation in 6 bullet points, keep numbers and file names:\n" + plain[:12000]}], conv=conv_id))["text"]
        else:
            s = "（本地摘要）" + " / ".join(m["content"][:60] for m in old if m["role"] == "user")[:1500]
    except CapError:
        return
    q("UPDATE agent_conversations SET summary=%s, summary_upto=%s WHERE id=%s", (s, upto, conv_id))
