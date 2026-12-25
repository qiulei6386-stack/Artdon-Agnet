"""HTTP audit middleware: captures authenticated writes, viewer 403 denials, before/after diffs, and delete snapshots."""
from __future__ import annotations

import json
import re
import time
from typing import Any
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool
from .audit_catalog import FIELD_LABELS, match_route
from .audit_service import compute_diff, fetch_snapshot, format_diff_summary, sanitize_data, write_audit
from .auth import decode_jwt

_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_SKIP_PATHS = {"/api/v1/whatsapp/webhook"}
_THROTTLE_RE = re.compile(r"^/api/v1/workflows/[^/]+/(layout|views)$")
_SECRET_KEYS_RE = re.compile(r"(password|passwd|secret|token|api_key|apikey|smtp_pass|imap_pass|cmb_apikey)", re.I)
_TARGET_KEYS = ("name", "title", "customer", "customer_name", "display_name", "email", "qid", "model_code", "po_number", "subject")
_throttle_map: dict[tuple[str, str], float] = {}


def _req_ip(request: Request) -> str:
    hdr = request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for") or ""
    if hdr:
        return hdr.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


def _should_throttle(actor: str, path: str) -> bool:
    if not _THROTTLE_RE.match(path):
        return False
    now = time.monotonic()
    if len(_throttle_map) > 2000:
        stale = [k for k, ts in _throttle_map.items() if now - ts > 120]
        for k in stale:
            _throttle_map.pop(k, None)
    key = (actor, path)
    last = _throttle_map.get(key, 0.0)
    if now - last < 60.0:
        return True
    _throttle_map[key] = now
    return False


async def _read_json_body(request: Request) -> tuple[dict[str, Any] | None, list[str]]:
    ctype = (request.headers.get("content-type") or "").lower()
    if not ctype.startswith("application/json"):
        return None, []
    try:
        clen = int(request.headers.get("content-length") or 0)
    except ValueError:
        clen = 0
    if clen > 65536:
        return None, []
    try:
        raw = await request.body()
        if not raw or len(raw) > 65536:
            return None, []
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return None, []
        updated_secrets = [str(k) for k, v in parsed.items() if _SECRET_KEYS_RE.search(str(k)) and v not in (None, "", False)]
        return sanitize_data(parsed), updated_secrets
    except Exception:
        return None, []


def _summarize_dict(d: dict[str, Any], limit: int = 5) -> str:
    parts: list[str] = []
    for k, v in d.items():
        if v in (None, "", [], {}):
            continue
        lbl = FIELD_LABELS.get(k, k)
        sv = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
        parts.append(f"{lbl}: {sv[:40]}")
        if len(parts) >= limit:
            break
    return "；".join(parts)[:280]


def _pick_target(after_lbl: str, before_lbl: str, res_id: str, body: dict[str, Any] | None) -> str:
    if after_lbl:
        return after_lbl[:120]
    if before_lbl:
        return before_lbl[:120]
    if body:
        for k in _TARGET_KEYS:
            val = body.get(k)
            if isinstance(val, str) and val.strip():
                return val.strip()[:120]
    return str(res_id or "")[:120]


async def audit_middleware(request: Request, call_next):
    method = request.method.upper()
    path = request.url.path
    if method not in _WRITE_METHODS or not path.startswith("/api/v1/") or path in _SKIP_PATHS:
        return await call_next(request)
    if request.headers.get("x-erp-sync-token") or request.headers.get("x-worker-token"):
        return await call_next(request)
    auth = request.headers.get("authorization") or ""
    if not auth.startswith("Bearer "):
        return await call_next(request)
    try:
        payload = decode_jwt(auth[7:].strip(), expected_purpose="access")
    except HTTPException:
        return await call_next(request)

    actor = str(payload.get("sub") or "")
    uid = int(payload["uid"]) if payload.get("uid") else None
    if not actor or _should_throttle(actor, path):
        return await call_next(request)

    route = match_route(method, path)
    ip = _req_ip(request)
    ua = (request.headers.get("user-agent") or "")[:240]
    body_sanitized, updated_secrets = await _read_json_body(request)

    before_lbl, before_snap = "", None
    snap_spec = route["snapshot_spec"]
    cat = route["category"]
    res_id = route["resource_id"]
    if snap_spec and cat in ("update", "delete", "action"):
        before_lbl, before_snap = await run_in_threadpool(fetch_snapshot, snap_spec, res_id, uid)

    t0 = time.monotonic()
    resp = await call_next(request)
    dur_ms = int((time.monotonic() - t0) * 1000)

    if getattr(request.state, "audit_logged", False):
        return resp

    ok = resp.status_code < 400
    after_lbl, after_snap = "", None
    diffs: list[dict[str, Any]] | None = None

    if ok and snap_spec and cat in ("update", "action"):
        after_lbl, after_snap = await run_in_threadpool(fetch_snapshot, snap_spec, res_id, uid)
        diffs = compute_diff(before_snap, after_snap) if (before_snap is not None or after_snap is not None) else []
        for sk in updated_secrets:
            if not any(d["field"] == sk for d in diffs):
                diffs.append({"field": sk, "label": FIELD_LABELS.get(sk, sk), "before": "***", "after": "(已更新)"})
    elif ok and cat == "create" and body_sanitized:
        after_snap = body_sanitized

    if not ok:
        detail = f"HTTP {resp.status_code} 操作未完成或被拒绝"
    elif cat == "delete":
        detail = f"已删除：{_summarize_dict(before_snap)}" if before_snap else (route["label"] + (f" ({res_id})" if res_id else ""))
    elif diffs:
        detail = format_diff_summary(diffs)
    elif body_sanitized:
        detail = _summarize_dict(body_sanitized) or route["label"]
    else:
        detail = route["label"]

    target = _pick_target(after_lbl, before_lbl, res_id, body_sanitized)
    await run_in_threadpool(
        write_audit, actor, route["action"], target, ip, ok, detail,
        user_id=uid, category=cat, module=route["module"], method=method, path=path,
        status_code=resp.status_code, resource_type=route["resource_type"], resource_id=res_id,
        before_json=before_snap, after_json=after_snap, diff_json=diffs if diffs else None,
        user_agent=ua, duration_ms=dur_ms,
    )
    return resp
