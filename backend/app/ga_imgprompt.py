"""出图描述：把对话里的需求写成一条完整的画面描述，再交给生图模型。

用户常常只说「重新生成图片」「再来一张」「亮一点」，这句话本身不是画面描述；
真正的内容在前面的消息里。这里结合最近几条用户消息（和上一次的画面描述）写出完整描述：
配置了 GPT 时由 GPT 改写成英文生图描述；没有时按规则把前面的描述和这次的要求拼在一起。
"""
import re
from typing import Any

from .ga_llm import CapError, chat, mode_of, q

FILLER = re.compile(r"重新|再来|再|生成|一张|一个|一幅|图片|图|出图|给我|帮我|请|直接|要的是|不是|代码|不要|换|来|吧|啊|呢|好|的|了|[\s，。！？、,.!?~～]")
IMG_HINT = re.compile(r"图|效果|海报|照片|插画|画|渲染|image|picture|photo|render|draw", re.I)


def thin(text: str) -> bool:
    """去掉「重新 / 生成 / 图片」这类词后几乎没剩内容：这句话只是在要图，没有描述画面。"""
    return len(FILLER.sub("", text or "")) < 4


def _history(task: dict[str, Any]) -> tuple[list[str], str]:
    conv = task.get("conversation_id")
    if not conv:
        return [], ""
    rows = q("""SELECT content FROM agent_messages WHERE conversation_id=%s AND role='user' AND NOT superseded AND id < %s
                ORDER BY id DESC LIMIT 8""", (conv, task.get("message_id") or 2**31 - 1), many=True)
    prev = q("""SELECT s.output_json->>'prompt' AS p FROM agent_steps s JOIN agent_tasks t ON t.id = s.task_id
                WHERE t.conversation_id=%s AND t.id < %s AND s.tool='generate_image' AND s.status='done' ORDER BY s.id DESC LIMIT 1""",
             (conv, task["id"]), one=True)
    return [r["content"] for r in reversed(rows) if (r["content"] or "").strip()], (prev or {}).get("p") or ""


FOLLOW = re.compile(r"^\s*(再|重新|换|改|更|把|加|去掉|不要|还是|亮|暗|大|小|多|少|颜色|背景|风格|角度)")
FRESH = re.compile(r"生成|画|做|设计|制作|渲染|来一?张|给我一?张|一只|一个|一张|一幅|generate|draw|create", re.I)


def fresh(text: str) -> bool:
    """这句话本身是一条新的画面描述（不是「再来 / 换成 / 亮一点」这类在上一张基础上改）。"""
    return not thin(text) and not FOLLOW.search(text or "") and bool(FRESH.search(text or "") or IMG_HINT.search(text or ""))


def basis(raw: str, msgs: list[str], prev_prompt: str) -> str:
    """规则版：新的画面描述直接用；追问和修改接在前面最近一条画面描述后面。"""
    if fresh(raw):
        return raw
    base = next((m for m in reversed(msgs) if m.strip() != raw.strip() and fresh(m)), "") or prev_prompt
    keep = len(FILLER.sub("", raw)) > 1  # 「亮一点」「换成北欧风」这类修改保留；只是「重新生成图片」就不重复
    return "\n".join(x for x in (base, raw if keep else "") if x) or raw


async def compose(task: dict[str, Any], raw: str) -> tuple[str, str]:
    """返回（交给生图模型的描述, 用来判断横竖版的中文依据）。"""
    msgs, prev_prompt = _history(task)
    base = basis(raw, msgs, prev_prompt)
    try:
        if mode_of("text") != "real":
            return base, base
        convo = "\n".join(f"- {m[:600]}" for m in msgs[-6:]) or f"- {raw}"
        res = await chat(task["owner"], [
            {"role": "system", "content": "You turn a chat into ONE prompt for an image generation model. The LAST user message is the instruction. "
             "If it is only a follow-up (e.g. 'regenerate', 'another one', 'I want an image, not code', 'make it warmer'), keep the subject and every "
             "detail from the earlier messages and the previous prompt, and apply the change. Write 60-160 words in English: subject, setting, "
             "style, composition, lighting, colours, materials, camera angle. Never mention code or SVG. Output only the prompt."},
            {"role": "user", "content": f"Earlier user messages (oldest first):\n{convo}\n\nPrevious image prompt: {prev_prompt or '(none)'}\n\nLatest message: {raw}"}],
            task=task["id"])
        out = (res.get("text") or "").strip().strip('"')
        return (out, base) if len(out) > 20 else (base, base)
    except (CapError, Exception):  # 改写失败时仍按规则版出图，不让整个任务失败
        return base, base
