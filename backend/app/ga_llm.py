"""GPT adapters for the general agent (server side only; the browser never sees a key).

Each capability is configured separately by an admin (provider + model + API style); nothing is hard-coded.
Endpoints follow the OpenAI docs: Chat Completions for chat / vision / streaming / function calling, the Responses API
with the `web_search` tool for searching (sources via include=["web_search_call.action.sources"], citations as
`url_citation` annotations), and /images/edits | /images/generations with background="transparent" + PNG for images.
A successful GET /models only proves the service is reachable, so every capability has its own probe.
The old run_task() used by existing business features is untouched.
"""
import base64
import json
import time
from typing import Any, AsyncIterator
import httpx
from .db import pool
from .system_telemetry import track_llm_call

CAPS = {
    "text": ("普通聊天 / 写作", "chat"), "vision": ("图片理解（多模态输入）", "chat"), "stream": ("流式输出", "chat"),
    "tools": ("工具调用（function calling）", "chat"), "web_search": ("联网检索（Responses web_search）", "responses"),
    "image_edit": ("图片编辑 / 去背（Images edits）", "images"), "image_generate": ("根据描述生成图片", "images"),
    "files": ("文件读取（服务端解析 PDF/DOCX/XLSX/CSV/TXT）", "local"), "ocr": ("扫描件识别（OCR）", "local"), "voice": ("语音转写 / 朗读", "audio"),
}


class CapError(Exception):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status  # not_configured / unauthorized / quota / failed / timeout


def q(sql: str, args: Any = (), one: bool = False, many: bool = False) -> Any:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            out = cur.fetchone() if one else cur.fetchall() if many else None
        conn.commit()
    return out


def samples_on() -> bool:
    from .disc_samples import samples_enabled
    return samples_enabled()


def config(cap: str) -> dict[str, Any]:
    """Capability config joined with the provider row. model falls back to the provider's admin-set default model."""
    row = q("SELECT * FROM agent_capabilities WHERE cap=%s", (cap,), one=True) or {"cap": cap, "provider": "openai", "model": "", "enabled": True, "is_fallback": False}
    prov = q("SELECT provider, display_name, base_url, api_key, default_model FROM llm_providers WHERE provider=%s", (row["provider"],), one=True) or {}
    model = row.get("model") or (prov.get("default_model") if cap in ("text", "vision", "stream", "tools", "web_search") else ("gpt-image-2.6-sunburst" if cap in ("image_edit", "image_generate") and row["provider"] == "openai" else ""))
    return {**row, "model": model, "base_url": (prov.get("base_url") or "").rstrip("/"), "api_key": prov.get("api_key") or "",
            "provider_name": prov.get("display_name") or row["provider"]}


def mode_of(cap: str) -> str:
    """'real' when configured, 'sample' for local test samples (dev only), otherwise raises not_configured."""
    c = config(cap)
    if CAPS[cap][1] == "local":
        return "local"
    if c.get("enabled") and c["api_key"] and c["base_url"] and c["model"]:
        return "real"
    if samples_on():
        return "sample"
    missing = [x for x, ok in (("API Key", c["api_key"]), ("Base URL", c["base_url"]), ("模型", c["model"])) if not ok]
    raise CapError("not_configured", f"{CAPS[cap][0]}未配置：缺少 {'、'.join(missing) or '启用'}（管理员在「GPT Agent → 能力」中设置）")


def usage(owner: str, cap: str, ok: bool, ms: int, *, conv: int | None = None, task: int | None = None, tool: str = "", provider: str = "", model: str = "",
          tin: int = 0, tout: int = 0, error: str = "", billing_key: str | None = None) -> None:
    q("""INSERT INTO agent_usage (owner, conversation_id, task_id, cap, provider, model, tool, ok, ms, tokens_in, tokens_out, error, billing_key)
         VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (billing_key) WHERE billing_key IS NOT NULL DO NOTHING""",
      (owner, conv, task, cap, provider, model, tool, ok, ms, tin, tout, error[:200], billing_key))


def _headers(c: dict[str, Any]) -> dict[str, str]:
    return {"authorization": f"Bearer {c['api_key']}"}


def _classify(resp: httpx.Response) -> CapError:
    try:
        err = (resp.json().get("error") or {})
    except Exception:
        err = {}
    msg = str(err.get("message") or resp.text[:160])
    if resp.status_code in (401, 403):
        return CapError("unauthorized", f"授权不足（HTTP {resp.status_code}）：{msg}")
    if resp.status_code == 429:
        return CapError("quota", f"额度或速率受限：{msg}")
    if resp.status_code == 404:
        return CapError("unsupported", f"网关不支持该接口或模型（HTTP 404）：{msg}")
    return CapError("failed", f"HTTP {resp.status_code}：{msg}")


def image_part(data: bytes, mime: str) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode()}"}}


async def _chat_via_responses(c: dict[str, Any], messages: list[dict[str, Any]], tools: list[dict], timeout: float) -> dict[str, Any]:
    inp = []
    for m in messages:
        ct = m.get("content")
        if isinstance(ct, list):
            parts = [{"type": "input_text", "text": p.get("text", "")} if p.get("type") == "text"
                     else {"type": "input_image", "image_url": (p.get("image_url") or {}).get("url", "")} for p in ct]
            inp.append({"role": m["role"], "content": parts})
        else:
            inp.append({"role": m["role"], "content": ct or ""})
    rtools = [{"type": "function", "name": t["function"]["name"], "description": t["function"].get("description", ""),
               "parameters": t["function"].get("parameters", {"type": "object", "properties": {}})} for t in tools]
    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.post(f"{c['base_url']}/responses", headers=_headers(c),
                              json={"model": c["model"], "input": inp, "tools": rtools, "tool_choice": "auto"})
    if r.status_code >= 400:
        raise _classify(r)
    j = r.json()
    text, tcalls = "", []
    for item in j.get("output") or []:
        if item.get("type") == "message":
            text += "".join(p.get("text") or "" for p in (item.get("content") or []) if p.get("type") == "output_text")
        elif item.get("type") == "function_call":
            tcalls.append({"id": item.get("call_id") or item.get("id") or "", "type": "function",
                           "function": {"name": item.get("name") or "", "arguments": item.get("arguments") or "{}"}})
    u = j.get("usage") or {}
    return {"text": text, "tool_calls": tcalls, "tin": int(u.get("input_tokens", 0)), "tout": int(u.get("output_tokens", 0)), "ms": int((time.perf_counter() - t0) * 1000)}


async def chat(owner: str, messages: list[dict[str, Any]], *, cap: str = "text", tools: list[dict] | None = None, conv: int | None = None,
               task: int | None = None, timeout: float = 90.0) -> dict[str, Any]:
    """One Chat Completions or Responses call (history, image parts, optional function tools)."""
    c = config(cap)
    t0 = time.perf_counter()
    try:
        with track_llm_call(c["provider"], c["model"], f"ga:{cap}"):
            if tools and c["provider"] == "openai" and str(c["model"]).lower().startswith("gpt-6"):
                rres = await _chat_via_responses(c, messages, tools, timeout)
                usage(owner, cap, True, rres["ms"], conv=conv, task=task, provider=c["provider"], model=c["model"], tin=rres["tin"], tout=rres["tout"])
                return {"text": rres["text"], "tool_calls": rres["tool_calls"], "model": c["model"], "provider": c["provider_name"], "fallback": c["is_fallback"]}
            body: dict[str, Any] = {"model": c["model"], "messages": messages}
            if tools:
                body["tools"], body["tool_choice"] = tools, "auto"
            async with httpx.AsyncClient(timeout=timeout) as client:
                r = await client.post(f"{c['base_url']}/chat/completions", headers=_headers(c), json=body)
        if r.status_code >= 400:
            raise _classify(r)
        j = r.json()
        msg = ((j.get("choices") or [{}])[0]).get("message") or {}
        u = j.get("usage") or {}
        usage(owner, cap, True, int((time.perf_counter() - t0) * 1000), conv=conv, task=task, provider=c["provider"], model=c["model"],
              tin=int(u.get("prompt_tokens", 0)), tout=int(u.get("completion_tokens", 0)))
        return {"text": msg.get("content") or "", "tool_calls": msg.get("tool_calls") or [], "model": c["model"], "provider": c["provider_name"], "fallback": c["is_fallback"]}
    except httpx.TimeoutException:
        usage(owner, cap, False, int((time.perf_counter() - t0) * 1000), conv=conv, task=task, provider=c["provider"], model=c["model"], error="timeout")
        raise CapError("timeout", "模型响应超时")
    except CapError as exc:
        usage(owner, cap, False, int((time.perf_counter() - t0) * 1000), conv=conv, task=task, provider=c["provider"], model=c["model"], error=str(exc))
        raise


async def chat_stream(owner: str, messages: list[dict[str, Any]], *, conv: int | None = None) -> AsyncIterator[str]:
    """Streaming Chat Completions: yields text deltas as they arrive."""
    c = config("stream" if mode_of("stream") == "real" else "text")
    t0, n = time.perf_counter(), 0
    with track_llm_call(c["provider"], c["model"], "ga:stream"):
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, read=60.0)) as client:
            async with client.stream("POST", f"{c['base_url']}/chat/completions", headers=_headers(c),
                                     json={"model": c["model"], "messages": messages, "stream": True}) as r:
                if r.status_code >= 400:
                    await r.aread()
                    raise _classify(r)
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        delta = (((json.loads(data).get("choices") or [{}])[0]).get("delta") or {}).get("content") or ""
                    except Exception:
                        delta = ""
                    if delta:
                        n += len(delta)
                        yield delta
    usage(owner, "stream", True, int((time.perf_counter() - t0) * 1000), conv=conv, provider=c["provider"], model=c["model"], tout=n // 4)


def parse_responses(j: dict[str, Any]) -> dict[str, Any]:
    """Responses API output -> text, url_citation annotations, consulted sources and the queries actually run."""
    text, cites, sources, queries = "", [], [], []
    for item in j.get("output") or []:
        if item.get("type") == "web_search_call":
            act = item.get("action") or {}
            queries += [x for x in ([act.get("query")] + list(act.get("queries") or [])) if x]
            sources += [{"url": s.get("url"), "title": s.get("title") or ""} for s in act.get("sources") or [] if s.get("url")]
        elif item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text":
                    base = len(text)
                    text += part.get("text") or ""
                    for a in part.get("annotations") or []:
                        if a.get("type") == "url_citation":
                            cites.append({"url": a.get("url"), "title": a.get("title") or "", "start": base + int(a.get("start_index", 0)), "end": base + int(a.get("end_index", 0))})
    return {"text": text, "citations": cites, "sources": sources, "queries": queries}


async def web_search(owner: str, query: str, *, task: int | None = None, conv: int | None = None, transport: Any = None, timeout: float = 45.0,
                     allowed_domains: list[str] | None = None) -> dict[str, Any]:
    c = config("web_search")
    tool: dict[str, Any] = {"type": "web_search"}
    if allowed_domains:
        tool["filters"] = {"allowed_domains": allowed_domains}
    body = {"model": c["model"] or "sample", "tools": [tool], "tool_choice": "auto", "include": ["web_search_call.action.sources"], "input": query}
    t0 = time.perf_counter()
    try:
        with track_llm_call(c["provider"], c["model"] or "sample", "ga:web_search"):
            async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
                r = await client.post(f"{c['base_url'] or 'https://api.openai.com/v1'}/responses", headers=_headers(c) if not transport else {}, json=body)
        if r.status_code >= 400:
            raise _classify(r)
        out = parse_responses(r.json())
        usage(owner, "web_search", True, int((time.perf_counter() - t0) * 1000), conv=conv, task=task, tool="web_search", provider=c["provider"], model=c["model"] or "sample")
        return out
    except httpx.TimeoutException:
        usage(owner, "web_search", False, int((time.perf_counter() - t0) * 1000), conv=conv, task=task, tool="web_search", error="timeout")
        raise CapError("timeout", f"联网检索超时（{int(timeout)} 秒）")
    except httpx.TransportError as exc:
        raise CapError("failed", f"联网检索连接失败：{str(exc)[:120]}")


def _prep_image_edit(raw: bytes, hd: bool = False) -> tuple[bytes, str]:
    import io
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
    w, h = im.size
    if hd:
        size = "2048x3072" if h > w * 1.15 else "3072x2048" if w > h * 1.15 else "2048x2048"
    else:
        size = "1536x2048" if h > w * 1.15 else "2048x1536" if w > h * 1.15 else "2048x2048"
    im.thumbnail((2048, 2048))
    buf = io.BytesIO()
    im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue(), size


async def image_request(owner: str, kind: str, prompt: str, image: bytes | None = None, mask: bytes | None = None, *,
                        size: str = "auto", bg: str = "transparent", quality: str = "high", hd: bool = False, task: int | None = None) -> bytes:
    """Images API edit / generate; returns decoded PNG bytes."""
    cap = "image_edit" if kind == "edit" else "image_generate"
    c = config(cap)
    t0 = time.perf_counter()
    with track_llm_call(c["provider"], c["model"], f"ga:{cap}"):
        async with httpx.AsyncClient(timeout=180.0) as client:
            if kind == "edit":
                img_png, auto_sz = _prep_image_edit(image or b"", hd=hd)
                files = {"image": ("input.png", img_png, "image/png")}
                if mask:
                    files["mask"] = ("mask.png", mask, "image/png")
                data = {"model": c["model"], "prompt": prompt, "output_format": "png", "size": auto_sz if size == "auto" else size, "quality": quality}
                if bg and bg != "auto":
                    data["background"] = bg
                r = await client.post(f"{c['base_url']}/images/edits", headers=_headers(c), files=files, data=data)
            else:
                payload = {"model": c["model"], "prompt": prompt, "output_format": "png", "size": "1024x1024" if size == "auto" else size, "quality": quality}
                if bg and bg != "auto":
                    payload["background"] = bg
                r = await client.post(f"{c['base_url']}/images/generations", headers=_headers(c), json=payload)
    ok = r.status_code < 400
    usage(owner, cap, ok, int((time.perf_counter() - t0) * 1000), task=task, tool=cap, provider=c["provider"], model=c["model"], error="" if ok else f"HTTP {r.status_code}")
    if not ok:
        raise _classify(r)
    return base64.b64decode(r.json()["data"][0]["b64_json"])


PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")


async def probe(cap: str, owner: str) -> tuple[str, str]:
    """Separate real check per capability (admin action; may cost a little). Returns (status, detail)."""
    kind = CAPS[cap][1]
    if kind == "local":
        if cap == "files":
            import docx, openpyxl, pypdf  # noqa: F401
            return "ok", "服务端可解析 PDF / DOCX / XLSX / CSV / TXT"
        import shutil
        return ("ok", "已安装 tesseract") if shutil.which("tesseract") else ("unavailable", "服务器未安装 OCR（tesseract），扫描件无法识别")
    try:
        mode = mode_of(cap)
    except CapError as exc:
        return exc.status, str(exc)
    if mode == "sample":
        return "sample", "未配置真实凭据：本地使用测试样例（不是 GPT 输出）"
    try:
        if cap in ("text", "stream"):
            if cap == "stream":
                got = "".join([d async for d in chat_stream(owner, [{"role": "user", "content": "Reply with: ok"}])])
            else:
                got = (await chat(owner, [{"role": "user", "content": "Reply with: ok"}], cap="text"))["text"]
            return ("ok", f"返回：{got[:40]}") if got else ("failed", "返回为空")
        if cap == "vision":
            got = await chat(owner, [{"role": "user", "content": [{"type": "text", "text": "What color is this pixel? one word"}, image_part(PIXEL, "image/png")]}], cap="vision")
            return "ok", f"可接收图片：{got['text'][:40]}"
        if cap == "tools":
            got = await chat(owner, [{"role": "user", "content": "Call the ping tool."}], cap="tools",
                             tools=[{"type": "function", "function": {"name": "ping", "description": "ping", "parameters": {"type": "object", "properties": {}}}}])
            return ("ok", "模型能发起工具调用") if got["tool_calls"] else ("partial", "接口可用，但模型没有发起工具调用")
        if cap == "web_search":
            got = await web_search(owner, "OpenAI official website")
            return ("ok", f"检索可用：{len(got['sources'])} 个来源，{len(got['citations'])} 条引用") if got["citations"] or got["sources"] else ("partial", "有回答但没有来源")
        if cap in ("image_edit", "image_generate"):
            return "untested", "图片接口探测会产生费用，未自动执行；可在任务中实际使用时验证"
        return "unsupported", "本版本尚未接入语音接口（需要 audio 转写 / 朗读权限与模型）"
    except CapError as exc:
        return exc.status, str(exc)
