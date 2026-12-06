"""API of the GPT general agent. Everything is scoped to the signed-in user (other users get 404). Live chat output is
streamed on the user's own request (Server-Sent Events), never on the shared WebSocket."""
import json
from typing import Any
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from . import ga_files as F
from .auth import require_user
from .ga_chat import conv_of, turn
from .ga_engine import create_task, retry_missing, revise
from .ga_llm import CAPS, config, mode_of, probe, q, samples_on, CapError

router = APIRouter(prefix="/api/v1/agent", tags=["gpt-agent"])
me = lambda u: str(u.get("sub"))


def need_admin(u: dict) -> None:
    if u.get("role") not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="只有管理员可以修改能力配置")


class MsgReq(BaseModel):
    content: str = ""
    mode: str = "auto"
    file_ids: list[int] = []


class TaskReq(BaseModel):
    goal: str
    input_file_ids: list[int] = []
    record_refs: list[dict[str, Any]] = []
    source: dict[str, Any] = {}
    deliverables: list[str] = []
    constraints: dict[str, Any] = {}
    idem_key: str | None = None


def _own_files(u: str, ids: list[int]) -> list[int]:
    for fid in ids:
        try:
            F.get(u, fid)
        except PermissionError:
            raise HTTPException(status_code=404, detail=f"文件 #{fid} 不存在或无权访问")
    return ids


def _task(u: str, tid: int) -> dict[str, Any]:
    t = q("SELECT * FROM agent_tasks WHERE id=%s", (tid,), one=True)
    if not t or t["owner"] != u:
        raise HTTPException(status_code=404, detail="任务不存在或无权访问")
    return t


def _sse(gen):
    async def body():
        async for ev in gen:
            yield "data: " + json.dumps(ev, ensure_ascii=False, default=str) + "\n\n"
    return StreamingResponse(body(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.get("/conversations")
def list_convs(search: str = "", user: dict = Depends(require_user)):
    rows = q("""SELECT c.id, c.title, c.updated_at FROM agent_conversations c WHERE c.owner=%s AND NOT c.deleted
                AND (%s = '' OR c.title ILIKE %s OR EXISTS (SELECT 1 FROM agent_messages m WHERE m.conversation_id=c.id AND m.content ILIKE %s))
                ORDER BY c.updated_at DESC LIMIT 200""", (me(user), search, f"%{search}%", f"%{search}%"), many=True)
    return rows


@router.post("/conversations")
def new_conv(body: dict[str, Any], user: dict = Depends(require_user)):
    return q("INSERT INTO agent_conversations (owner, title) VALUES (%s,%s) RETURNING id, title, updated_at", (me(user), (body.get("title") or "新对话")[:80]), one=True)


@router.patch("/conversations/{cid}")
def rename(cid: int, body: dict[str, Any], user: dict = Depends(require_user)):
    try:
        conv_of(me(user), cid)
    except PermissionError:
        raise HTTPException(status_code=404, detail="会话不存在")
    if "refs" in body:
        q("UPDATE agent_conversations SET refs_json=%s::jsonb WHERE id=%s", (json.dumps(body["refs"], ensure_ascii=False), cid))
    if body.get("title"):
        q("UPDATE agent_conversations SET title=%s WHERE id=%s", (body["title"][:80], cid))
    return {"ok": True}


@router.delete("/conversations/{cid}")
def delete_conv(cid: int, user: dict = Depends(require_user)):
    try:
        conv_of(me(user), cid)
    except PermissionError:
        raise HTTPException(status_code=404, detail="会话不存在")
    q("UPDATE agent_conversations SET deleted=TRUE WHERE id=%s", (cid,))
    return {"ok": True}


@router.get("/conversations/{cid}")
def get_conv(cid: int, user: dict = Depends(require_user)):
    try:
        c = conv_of(me(user), cid)
    except PermissionError:
        raise HTTPException(status_code=404, detail="会话不存在")
    msgs = q("SELECT * FROM agent_messages WHERE conversation_id=%s ORDER BY id", (cid,), many=True)
    fids = sorted({f for m in msgs for f in (m["file_ids"] or [])})
    files = [F.public(r) for r in q("SELECT * FROM agent_files WHERE owner=%s AND id = ANY(%s)", (me(user), fids), many=True)] if fids else []
    return {"conversation": c, "messages": msgs, "files": files}


def _start(u: str, cid: int, content: str, mode: str, file_ids: list[int], edited_from: int | None = None):
    um = q("""INSERT INTO agent_messages (conversation_id, owner, role, content, mode, file_ids, edited_from) VALUES (%s,%s,'user',%s,%s,%s::jsonb,%s) RETURNING *""",
           (cid, u, content, mode, json.dumps(file_ids), edited_from), one=True)
    am = q("INSERT INTO agent_messages (conversation_id, owner, role, parent_id, status) VALUES (%s,%s,'assistant',%s,'streaming') RETURNING id", (cid, u, um["id"]), one=True)
    c = q("SELECT title FROM agent_conversations WHERE id=%s", (cid,), one=True)
    if c["title"] == "新对话" and content:
        q("UPDATE agent_conversations SET title=%s WHERE id=%s", (content[:30], cid))

    async def gen():
        yield {"type": "ids", "user_id": um["id"], "assistant_id": am["id"]}
        async for ev in turn(u, cid, um, am["id"]):
            yield ev
    return gen()


@router.post("/conversations/{cid}/messages")
async def send(cid: int, req: MsgReq, user: dict = Depends(require_user)):
    try:
        conv_of(me(user), cid)
    except PermissionError:
        raise HTTPException(status_code=404, detail="会话不存在")
    return _sse(_start(me(user), cid, req.content, req.mode, _own_files(me(user), req.file_ids)))


def _msg(u: str, mid: int) -> dict[str, Any]:
    m = q("SELECT * FROM agent_messages WHERE id=%s", (mid,), one=True)
    if not m or m["owner"] != u:
        raise HTTPException(status_code=404, detail="消息不存在")
    return m


@router.post("/messages/{mid}/stop")
def stop(mid: int, user: dict = Depends(require_user)):
    _msg(me(user), mid)
    q("UPDATE agent_messages SET stop_requested=TRUE WHERE id=%s", (mid,))
    return {"ok": True}


@router.post("/messages/{mid}/regenerate")
async def regenerate(mid: int, user: dict = Depends(require_user)):
    a = _msg(me(user), mid)
    um = q("SELECT * FROM agent_messages WHERE id=%s", (a["parent_id"],), one=True)
    q("UPDATE agent_messages SET superseded=TRUE WHERE id=%s", (mid,))
    am = q("INSERT INTO agent_messages (conversation_id, owner, role, parent_id, status, variant) VALUES (%s,%s,'assistant',%s,'streaming',%s) RETURNING id",
           (a["conversation_id"], me(user), um["id"], a["variant"] + 1), one=True)

    async def gen():
        yield {"type": "ids", "user_id": um["id"], "assistant_id": am["id"]}
        async for ev in turn(me(user), a["conversation_id"], {**um, "id": f"{um['id']}-r{a['variant'] + 1}"}, am["id"]):
            yield ev
    return _sse(gen())


@router.post("/messages/{mid}/edit")
async def edit(mid: int, req: MsgReq, user: dict = Depends(require_user)):
    m = _msg(me(user), mid)
    q("UPDATE agent_messages SET superseded=TRUE WHERE conversation_id=%s AND id >= %s", (m["conversation_id"], mid))
    return _sse(_start(me(user), m["conversation_id"], req.content, req.mode or m["mode"], _own_files(me(user), req.file_ids or m["file_ids"]), edited_from=mid))


@router.post("/files")
async def upload(file: UploadFile = File(...), user: dict = Depends(require_user)):
    data = await file.read()
    try:
        row = F.save(me(user), file.filename or "upload.bin", data, "upload", mime=file.content_type or "")
    except F.FileProblem as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return F.public(row)


@router.get("/files/{fid}")
def download(fid: int, user: dict = Depends(require_user)):
    try:
        row = F.get(me(user), fid)
    except PermissionError:
        raise HTTPException(status_code=404, detail="文件不存在或无权访问")
    return FileResponse(row["path"], media_type=row["mime"], filename=row["name"], headers={"Cache-Control": "no-store"})


@router.post("/tasks")
async def new_task(req: TaskReq, user: dict = Depends(require_user)):
    if not req.goal.strip():
        raise HTTPException(status_code=400, detail="请写明目标")
    _own_files(me(user), req.input_file_ids)
    t, created = await create_task(me(user), req.model_dump())
    return {"task_id": t["id"], "duplicate": not created, "status": t["status"]}


@router.get("/tasks")
def list_tasks(source_kind: str = "", source_node: str = "", user: dict = Depends(require_user)):
    return q("""SELECT id, goal, status, summary, source_json, created_at, finished_at FROM agent_tasks WHERE owner=%s
                AND (%s='' OR source_json->>'kind'=%s) AND (%s='' OR source_json->>'node'=%s) ORDER BY id DESC LIMIT 50""",
             (me(user), source_kind, source_kind, source_node, source_node), many=True)


@router.get("/tasks/{tid}")
def get_task(tid: int, user: dict = Depends(require_user)):
    t = _task(me(user), tid)
    steps = q("SELECT key, tool, status, attempt, args_json, output_json, error, started_at, finished_at FROM agent_steps WHERE task_id=%s ORDER BY id", (tid,), many=True)
    events = q("SELECT * FROM agent_events WHERE task_id=%s ORDER BY id", (tid,), many=True)
    files = [F.public(r) for r in q("SELECT * FROM agent_files WHERE owner=%s AND (task_id=%s OR id = ANY(%s)) ORDER BY id", (me(user), tid, [int(x) for x in t["input_file_ids"]]), many=True)]
    hand = q("SELECT * FROM agent_handoffs WHERE task_id=%s ORDER BY id", (tid,), many=True)
    return {"task": t, "steps": steps, "events": events, "files": files, "handoffs": hand}


@router.post("/tasks/{tid}/retry")
async def retry(tid: int, user: dict = Depends(require_user)):
    _task(me(user), tid)
    return {"rerun": await retry_missing(tid)}


@router.post("/tasks/{tid}/revise")
async def revise_one(tid: int, body: dict[str, Any], user: dict = Depends(require_user)):
    _task(me(user), tid)
    try:
        out = await revise(tid, body.get("key", ""), body.get("instruction", ""))
    except (ValueError, CapError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"file_ids": out.get("files"), "note": out.get("note")}


@router.post("/tasks/{tid}/cancel")
def cancel(tid: int, user: dict = Depends(require_user)):
    _task(me(user), tid)
    q("UPDATE agent_tasks SET cancel_requested=TRUE WHERE id=%s", (tid,))
    return {"ok": True}


@router.post("/tasks/{tid}/supply")
async def supply(tid: int, body: dict[str, Any], user: dict = Depends(require_user)):
    t = _task(me(user), tid)
    ids = _own_files(me(user), [int(x) for x in body.get("file_ids") or []])
    q("UPDATE agent_tasks SET input_file_ids=%s::jsonb, goal=goal || %s, status='queued', question='', plan_json=CASE WHEN status='needs_input' THEN '[]'::jsonb ELSE plan_json END WHERE id=%s",
      (json.dumps(sorted(set(t["input_file_ids"] + ids))), ("\n补充：" + body["note"]) if body.get("note") else "", tid))
    from .ga_engine import ev, execute
    import asyncio
    ev(tid, "supplied", f"用户补充了 {len(ids)} 个文件" + (f"：{body.get('note')}" if body.get("note") else ""))
    asyncio.create_task(execute(tid))
    return {"ok": True}


@router.post("/tasks/{tid}/handoff")
def handoff(tid: int, body: dict[str, Any], user: dict = Depends(require_user)):
    t = _task(me(user), tid)
    ids = [int(x) for x in body.get("file_ids") or []]
    for fid in ids:
        row = F.get(me(user), fid)
        if row.get("task_id") != tid:
            raise HTTPException(status_code=400, detail=f"文件 #{fid} 不是本任务的产物")
    target = body.get("target") or t["source_json"]
    h = q("INSERT INTO agent_handoffs (owner, task_id, file_ids, target_json, note) VALUES (%s,%s,%s::jsonb,%s::jsonb,%s) RETURNING *",
          (me(user), tid, json.dumps(ids), json.dumps(target, ensure_ascii=False), body.get("note", "")[:300]), one=True)
    from .ga_engine import ev
    ev(tid, "handoff", f"回传 {len(ids)} 个产物给「{target.get('label') or target.get('node') or '来源节点'}」（只交接文件，不发送、不发布）", files=ids)
    return h


@router.get("/handoffs")
def handoffs(node: str = "", user: dict = Depends(require_user)):
    return q("""SELECT h.*, t.goal FROM agent_handoffs h JOIN agent_tasks t ON t.id=h.task_id WHERE h.owner=%s AND (%s='' OR h.target_json->>'node'=%s)
                ORDER BY h.id DESC LIMIT 30""", (me(user), node, node), many=True)


@router.get("/capabilities")
def capabilities(user: dict = Depends(require_user)):
    out = []
    for cap, (label, api) in CAPS.items():
        c = config(cap)
        try:
            mode = mode_of(cap)
        except CapError as exc:
            mode = "not_configured:" + str(exc)
        if cap == "voice" or (cap == "ocr" and not __import__("shutil").which("tesseract")):
            mode = "unsupported" if cap == "voice" else "unavailable"  # 语音本期不做；OCR 引擎未安装时如实显示
        out.append({"cap": cap, "label": label, "api": api, "provider": c.get("provider_name"), "model": c.get("model") or "", "enabled": c.get("enabled", True),
                    "is_fallback": c.get("is_fallback", False), "mode": mode, "probe_status": c.get("probe_status", "untested"), "probe_detail": c.get("probe_detail", ""),
                    "probed_at": c.get("probed_at"), "has_key": bool(c.get("api_key"))})
    return {"caps": out, "samples": samples_on(), "admin": user.get("role") == "admin"}


@router.put("/capabilities/{cap}")
def set_cap(cap: str, body: dict[str, Any], user: dict = Depends(require_user)):
    need_admin(user)
    if cap not in CAPS:
        raise HTTPException(status_code=404, detail="未知能力")
    q("""INSERT INTO agent_capabilities (cap, provider, model, api_mode, enabled, is_fallback) VALUES (%s,%s,%s,%s,%s,%s)
         ON CONFLICT (cap) DO UPDATE SET provider=EXCLUDED.provider, model=EXCLUDED.model, api_mode=EXCLUDED.api_mode, enabled=EXCLUDED.enabled,
         is_fallback=EXCLUDED.is_fallback, probe_status='untested', updated_at=NOW()""",
      (cap, body.get("provider", "openai"), body.get("model", "").strip(), CAPS[cap][1], bool(body.get("enabled", True)), bool(body.get("is_fallback", False))))
    return {"ok": True}


@router.post("/capabilities/{cap}/probe")
async def run_probe(cap: str, user: dict = Depends(require_user)):
    need_admin(user)
    status, detail = await probe(cap, me(user))
    q("""INSERT INTO agent_capabilities (cap, probe_status, probe_detail, probed_at) VALUES (%s,%s,%s,NOW())
         ON CONFLICT (cap) DO UPDATE SET probe_status=EXCLUDED.probe_status, probe_detail=EXCLUDED.probe_detail, probed_at=NOW()""", (cap, status, detail[:300]))
    return {"cap": cap, "status": status, "detail": detail}


@router.get("/prefs")
def get_prefs(user: dict = Depends(require_user)):
    return q("SELECT * FROM agent_prefs WHERE owner=%s", (me(user),), one=True) or {"enabled": False, "tone": "", "language": ""}


@router.put("/prefs")
def put_prefs(body: dict[str, Any], user: dict = Depends(require_user)):
    q("""INSERT INTO agent_prefs (owner, enabled, tone, language) VALUES (%s,%s,%s,%s) ON CONFLICT (owner) DO UPDATE SET enabled=EXCLUDED.enabled,
         tone=EXCLUDED.tone, language=EXCLUDED.language, updated_at=NOW()""", (me(user), bool(body.get("enabled")), body.get("tone", "")[:60], body.get("language", "")[:30]))
    return {"ok": True}


@router.delete("/prefs")
def clear_prefs(user: dict = Depends(require_user)):
    q("DELETE FROM agent_prefs WHERE owner=%s", (me(user),))
    return {"ok": True}


@router.post("/dev/samples")
def dev_samples(user: dict = Depends(require_user)):
    """Local only: put the test lamp photo, spec sheet, proposal and quote workbook into the user's files."""
    if not samples_on():
        raise HTTPException(status_code=404, detail="仅本地开发环境可用")
    from .ga_samples import lamp_photo, proposal_docx, quote_xlsx, spec_pdf
    rows = [F.save(me(user), n, d(), "upload") for n, d in (("lumeo-tl20-photo.jpg", lamp_photo), ("lumeo-tl20-spec.pdf", spec_pdf),
                                                             ("hotel-lobby-proposal.docx", proposal_docx), ("quote-two-sheets.xlsx", quote_xlsx))]
    return [F.public(r) for r in rows]


@router.post("/dev/state")
def dev_state(body: dict[str, Any], user: dict = Depends(require_user)):
    if not samples_on():
        raise HTTPException(status_code=404, detail="仅本地开发环境可用")
    from .ga_samples import STATE
    for k in ("search_timeout", "site_down"):
        if k in body:
            STATE[k] = bool(body[k])
    return STATE
