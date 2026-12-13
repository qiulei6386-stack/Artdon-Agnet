"""GPT-6 对话：模型自己决定联网检索、生成新图或在原图上修改（ga_chat.turn 调用）。"""
from typing import Any, AsyncIterator

from . import ga_files as F
from . import ga_llm_stream as S
from .ga_engine import create_task
from .ga_llm import q
from .gz_bridge_client import is_bridge_configured
from .gz_quote_third_party import visual_search_third_party
from .gz_third_party_lookup import format_gz_lookup_for_chat, lookup_gz_catalog_and_bom, should_prelookup_gz


def _model_name() -> str:
    try:
        from .ga_llm import config
        return config("stream")["model"] or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def conv_images(owner: str, conv_id: int, limit: int = 8) -> list[dict[str, Any]]:
    """这段对话里的图片（用户上传的 + 生成 / 改出来的），最新的在前。"""
    rows = q("""SELECT f.id, f.name, f.deliverable_key, f.created_at FROM agent_files f
                WHERE f.owner=%s AND f.mime LIKE 'image/%%' AND (
                  f.id IN (SELECT (jsonb_array_elements_text(m.file_ids))::int FROM agent_messages m WHERE m.conversation_id=%s AND m.role='user' AND NOT m.superseded)
                  OR f.task_id IN (SELECT t.id FROM agent_tasks t WHERE t.conversation_id=%s))
                ORDER BY f.created_at DESC, f.id DESC LIMIT %s""", (owner, conv_id, conv_id, limit), many=True)
    return rows



async def _smart(owner: str, conv_id: int, user_msg: dict[str, Any], assistant_id: int, msgs: list[dict[str, Any]], files: list[dict]) -> AsyncIterator[dict[str, Any]]:
    """GPT-6 流式回复：模型可以自己联网检索（带出处）或调用生成图片（建出图任务）。"""
    text, final, stopped = "", {}, False
    imgs = conv_images(owner, conv_id)
    funcs = [S.IMAGE_TOOL]
    if is_bridge_configured():
        funcs.append(S.GZ_SEARCH_TOOL)
    if imgs:
        kinds = {"image_gen": "generated earlier", "image_edit": "edited earlier", "cutout": "transparent cut-out", "white": "white-background version", "upscale": "3K upscale"}
        lines = [f"#{r['id']} {r['name']} ({kinds.get(r['deliverable_key'] or '', 'uploaded by the user')})" + (" ← newest" if i == 0 else "") for i, r in enumerate(imgs)]
        msgs = msgs[:1] + [{"role": "system", "content": "Images in this conversation (newest first), usable with edit_image:\n" + "\n".join(lines)}] + msgs[1:]
        funcs.append(S.EDIT_TOOL)
    user_txt = str(user_msg.get("content") or "")
    looked_gz = False
    if should_prelookup_gz(user_txt):
        looked_gz = True
        yield {"type": "status", "text": "正在实时检索广州供应商资料库与 ERP BOM…"}
        pre = await lookup_gz_catalog_and_bom(owner, user_txt, limit=6)
        msgs = msgs[:1] + [{"role": "system", "content": format_gz_lookup_for_chat(pre)}] + msgs[1:]
    img_f = next((f for f in files if (f.get("mime") or "").startswith("image/")), None)
    if img_f and is_bridge_configured():
        try:
            yield {"type": "status", "text": "正在用广州第三方产品图库视觉比对…"}
            vis_res = await visual_search_third_party(owner, F.data(img_f), limit=5)
            v_hits = [h for h in (vis_res.get("hits") or []) if float(h.get("visual_score") or 0.0) >= 55.0]
            if v_hits:
                looked_gz = True
                v_lines = ["[Guangzhou Third-Party Visual Image Match — Authoritative Real Data]"]
                for h in v_hits:
                    pr = f"¥{h['min_price']:g} {h['currency']}" if h.get("min_price") is not None else "待核价"
                    v_lines.append(f"  * 视觉相似度={h['visual_score']}% | 型号={h['supplier_model']} | 供应商={h['supplier_name']} | 名称={h['product_name']} | 功率={h['power_label'] or '—'} | 开孔={h['cutout'] or '—'} | 采购价={pr} | 来源={h['source_doc_title']} {h['source_loc_label']}")
                msgs = msgs[:1] + [{"role": "system", "content": "\n".join(v_lines)}] + msgs[1:]
        except Exception:
            pass
    async for ev in S.respond(owner, msgs, conv=conv_id, functions=funcs):
        if ev["type"] == "final":
            final = ev
            break
        if q("SELECT stop_requested FROM agent_messages WHERE id=%s", (assistant_id,), one=True)["stop_requested"]:
            stopped = True
            break
        if ev["type"] == "delta":
            text += ev["text"]
        yield ev
    gz_call = next((x for x in final.get("calls") or [] if x["name"] == "search_gz_products" and (x["args"].get("query") or "").strip()), None)
    if gz_call and not stopped:
        q_str = str(gz_call["args"]["query"]).strip()
        looked_gz = True
        yield {"type": "status", "text": f"正在查询广州资料库：{q_str[:40]}…"}
        gz_res = await lookup_gz_catalog_and_bom(owner, q_str, limit=8)
        msgs = msgs + [{"role": "system", "content": format_gz_lookup_for_chat(gz_res)}]
        text2 = ""
        async for ev in S.respond(owner, msgs, conv=conv_id, functions=[f for f in funcs if f["name"] != "search_gz_products"]):
            if ev["type"] == "final":
                final = ev
                break
            if q("SELECT stop_requested FROM agent_messages WHERE id=%s", (assistant_id,), one=True)["stop_requested"]:
                stopped = True
                break
            if ev["type"] == "delta":
                text2 += ev["text"]
            yield ev
        text = text2 or text
    cites = final.get("citations") or [{"url": x["url"], "title": x["title"]} for x in final.get("sources") or []]
    cites = [{"url": x["url"], "title": x.get("title") or ""} for x in cites if x.get("url")]
    cites = list({x["url"]: x for x in cites}.values())
    model = final.get("model") or ""
    note = f"GPT 对话 · {model}" + (" · 已查广州资料库" if looked_gz else "") + (" · 已联网检索" if final.get("searched") else "")
    kind, task_id, status = ("web_search" if final.get("searched") else "chat"), None, ("stopped" if stopped else "done")
    edit = next((x for x in final.get("calls") or [] if x["name"] == "edit_image" and (x["args"].get("prompt") or "").strip()), None)
    call = None if edit else next((x for x in final.get("calls") or [] if x["name"] == "generate_image" and (x["args"].get("prompt") or "").strip()), None)
    if edit and imgs and not stopped:
        ids = {r["id"] for r in imgs}
        try:
            fid = int(edit["args"].get("file_id"))
        except (TypeError, ValueError):
            fid = 0
        fid = fid if fid in ids else imgs[0]["id"]  # 模型给的编号不在这段对话里时，用最新的一张
        task, _ = await create_task(owner, {"goal": user_msg["content"] or edit["args"]["prompt"][:200], "input_file_ids": [fid], "conversation_id": conv_id,
                                            "message_id": assistant_id, "source": {"kind": "chat", "label": "聊天", "conversation_id": conv_id},
                                            "idem_key": f"msg:{user_msg['id']}", "planner": "GPT 判断需要在原图上修改",
                                            "plan": [{"key": "image_edit", "tool": "edit_image", "args": {"file_id": fid, "prompt": edit["args"]["prompt"][:4000]}, "deps": []},
                                                     {"key": "check", "tool": "check_deliverables", "args": {}, "deps": ["image_edit"], "soft": True, "final": True}]})
        task_id, kind, status = task["id"], "task", "task"
        yield {"type": "status", "text": f"正在原图上修改（任务 #{task_id}）"}
        text = (text + "\n\n" if text.strip() else "") + f"正在原图 #{fid} 上修改（任务 #{task_id}），大约需要 20–60 秒，完成后图片会显示在下方。"
        note = f"AI 改图 · 修改说明由 {model} 撰写"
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
