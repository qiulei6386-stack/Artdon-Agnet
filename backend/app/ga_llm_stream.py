"""GPT Agent 对话的流式回复（OpenAI Responses API）：模型自己决定是否联网检索、是否生成图片，并带思考强度。

事件：
  {"type": "delta", "text": ...}        回复文字片段
  {"type": "status", "text": ...}       正在联网检索 / 正在思考 等进度
  {"type": "final", "text", "citations", "sources", "queries", "calls", "searched"}   结束时一次
calls 是模型发起的函数调用（目前只有 generate_image），由对话层去创建任务。
"""
import json
import time
from typing import Any, AsyncIterator

import httpx

from .ga_llm import _classify, _headers, config, parse_responses, usage
from .system_telemetry import track_llm_call

EFFORT = "medium"  # 思考强度：简单问题模型会自动少想，难题多想
IMAGE_TOOL = {"type": "function", "name": "generate_image",
              "description": "Create a NEW picture for the user (rendering, scene, poster, product visual, illustration). "
                             "Call it whenever the user wants to see an image, including follow-ups like 'regenerate', 'another one', "
                             "'make it brighter'. Write a complete, detailed prompt that keeps every detail from earlier messages.",
              "parameters": {"type": "object", "properties": {
                  "prompt": {"type": "string", "description": "Full image description (subject, setting, style, composition, lighting, colours, materials)."},
                  "orientation": {"type": "string", "enum": ["landscape", "portrait", "square"]}},
                  "required": ["prompt"]}}

EDIT_TOOL = {"type": "function", "name": "edit_image",
             "description": "Edit an EXISTING image from this conversation (a photo the user uploaded, or an earlier result): add, remove or change "
                            "specific things while keeping everything else exactly as it is (same layout, products, background, angle, crop). Use this — "
                            "not generate_image — whenever the user wants changes made on their own picture, e.g. 'add lights on these tracks'.",
             "parameters": {"type": "object", "properties": {
                 "file_id": {"type": "integer", "description": "Id of the image to edit, from the list of images in this conversation."},
                 "prompt": {"type": "string", "description": "Exactly what to change, then an explicit instruction to keep every other part of the image unchanged."}},
                 "required": ["file_id", "prompt"]}}

GZ_SEARCH_TOOL = {"type": "function", "name": "search_gz_products",
                  "description": "Search Guangzhou ERP live databases — BOTH Artdon own 595+ BOM models AND the Third-Party Supplier Document Center "
                                 "(supplier_product_index, e.g. LZ71003, LZ71005, LZ5001, 瑞象, 瑞耐, 射灯, 开孔35mm). Call this whenever the user asks "
                                 "whether a luminaire model/product/supplier/price exists or uploads a screenshot/table containing product codes.",
                  "parameters": {"type": "object", "properties": {
                      "query": {"type": "string", "description": "Model code(s) e.g. 'LZ71003 LZ71005', supplier name, or specs e.g. '锐象 开孔35mm 8W 射灯'."}},
                      "required": ["query"]}}


def supports(cap: str = "stream") -> bool:
    """只有 OpenAI 的 GPT-6 系列走 Responses 流式 + 工具；其他服务商继续用原来的流式聊天。"""
    c = config(cap)
    return c["provider"] == "openai" and str(c["model"]).lower().startswith("gpt-6") and bool(c["api_key"])


def to_input(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Chat 格式的消息 -> (instructions, Responses input)。"""
    sys, inp = [], []
    for m in messages:
        if m["role"] == "system":
            sys.append(m["content"] if isinstance(m["content"], str) else "")
            continue
        ct = m.get("content")
        if isinstance(ct, list):
            ct = [{"type": "input_text", "text": p.get("text", "")} if p.get("type") == "text"
                  else {"type": "input_image", "image_url": (p.get("image_url") or {}).get("url", "")} for p in ct]
        inp.append({"role": m["role"], "content": ct or ""})
    return "\n\n".join(sys), inp


async def respond(owner: str, messages: list[dict[str, Any]], *, conv: int | None = None, web: bool = True,
                  functions: list[dict[str, Any]] | None = None, effort: str = EFFORT) -> AsyncIterator[dict[str, Any]]:
    c = config("stream")
    instructions, inp = to_input(messages)
    tools: list[dict[str, Any]] = ([{"type": "web_search"}] if web else []) + list(functions if functions is not None else [IMAGE_TOOL])
    body: dict[str, Any] = {"model": c["model"], "instructions": instructions, "input": inp, "stream": True, "reasoning": {"effort": effort},
                            "include": ["web_search_call.action.sources"] if web else []}
    if tools:
        body["tools"], body["tool_choice"] = tools, "auto"
    t0, final, searched, said = time.perf_counter(), None, False, set()
    with track_llm_call(c["provider"], c["model"], "ga:stream"):
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, read=120.0)) as client:
            async with client.stream("POST", f"{c['base_url']}/responses", headers=_headers(c), json=body) as r:
                if r.status_code >= 400:
                    await r.aread()
                    usage(owner, "stream", False, int((time.perf_counter() - t0) * 1000), conv=conv, provider=c["provider"], model=c["model"], error=f"HTTP {r.status_code}")
                    raise _classify(r)
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        d = json.loads(line[5:])
                    except ValueError:
                        continue
                    t = d.get("type", "")
                    if t == "response.output_text.delta" and d.get("delta"):
                        yield {"type": "delta", "text": d["delta"]}
                    elif t.startswith("response.web_search_call") and "search" not in said:
                        searched = True
                        said.add("search")
                        yield {"type": "status", "text": "正在联网检索…"}
                    elif t == "response.function_call_arguments.delta" and "tool" not in said:
                        said.add("tool")
                        yield {"type": "status", "text": "正在调用工具…"}
                    elif t == "response.completed":
                        final = d.get("response") or {}
                    elif t in ("response.failed", "error"):
                        msg = ((d.get("response") or {}).get("error") or d.get("error") or {}).get("message") or "模型返回错误"
                        usage(owner, "stream", False, int((time.perf_counter() - t0) * 1000), conv=conv, provider=c["provider"], model=c["model"], error=msg[:200])
                        from .ga_llm import CapError
                        raise CapError("failed", msg[:300])
    final = final or {}
    out = parse_responses(final)
    calls = []
    for item in final.get("output") or []:
        if item.get("type") == "function_call":
            try:
                args = json.loads(item.get("arguments") or "{}")
            except ValueError:
                args = {}
            calls.append({"name": item.get("name") or "", "args": args})
    u = final.get("usage") or {}
    usage(owner, "stream", True, int((time.perf_counter() - t0) * 1000), conv=conv, provider=c["provider"], model=c["model"],
          tin=int(u.get("input_tokens", 0)), tout=int(u.get("output_tokens", 0)))
    yield {"type": "final", **out, "calls": calls, "searched": searched or bool(out["queries"]), "model": c["model"]}
