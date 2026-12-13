"""Signed HTTPS bridge client connecting Tokyo AI Agent Center to Guangzhou ERP (/api/ai-bridge/v1)."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
import urllib.parse
import uuid
from typing import Any

import httpx

from .config import settings
from .db import pool

_KNOWN_ERP_USERNAMES = {"qiulei", "sukie", "ql", "mini", "amy"}


class BridgeError(RuntimeError):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = int(status_code)
        self.message = str(message)


def is_bridge_configured() -> bool:
    return bool(settings.gz_bridge_url and settings.gz_bridge_secret)


def resolve_bridge_actor(user_or_name: dict[str, Any] | str | None) -> str:
    """Resolve authenticated Tokyo user/task owner into an authoritative Guangzhou ERP actor."""
    uname = ""
    role = ""
    if isinstance(user_or_name, dict):
        uname = str(user_or_name.get("sub") or user_or_name.get("username") or "").strip()
        role = str(user_or_name.get("role") or "").strip()
    elif isinstance(user_or_name, str):
        uname = user_or_name.strip()

    if uname:
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT username, role, source, gz_user_id FROM users WHERE lower(username)=lower(%s) AND status='active' LIMIT 1",
                (uname,),
            )
            row = cur.fetchone()
        if row:
            if row.get("gz_user_id"):
                return str(int(row["gz_user_id"]))
            uname = str(row["username"])
            role = str(row["role"] or role)
            if row.get("source") == "gz_erp":
                return uname.lower()

    low = uname.lower()
    if low in _KNOWN_ERP_USERNAMES:
        return low
    if (low == "admin" or role in ("admin", "super_admin")) and settings.gz_bridge_default_actor:
        return settings.gz_bridge_default_actor
    if not uname and settings.gz_bridge_default_actor:
        return settings.gz_bridge_default_actor
    raise PermissionError("当前账号未绑定广州 ERP 身份（gz_user_id），禁止跨服访问")


def _write_audit(method: str, endpoint: str, actor: str, status_code: int, latency_ms: int, ok: bool, error: str, nonce: str) -> None:
    try:
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """INSERT INTO wf_bridge_audit_logs
                   (direction, method, endpoint, actor, status_code, latency_ms, ok, error, request_nonce)
                   VALUES ('outbound', %s, %s, %s, %s, %s, %s, %s, %s)""",
                (method, endpoint[:240], actor[:64], status_code, latency_ms, ok, (error or "")[:300], nonce[:64]),
            )
            conn.commit()
    except Exception:
        pass


def _sign_headers(method: str, request_uri: str, actor: str, raw_body: bytes) -> tuple[dict[str, str], str]:
    ts = str(int(time.time()))
    nonce = uuid.uuid4().hex
    body_hash = hashlib.sha256(raw_body).hexdigest()
    canonical = f"{method.upper()}\n{request_uri}\n{ts}\n{nonce}\n{actor}\n{body_hash}"
    sig = hmac.new(settings.gz_bridge_secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()
    headers = {
        "X-Bridge-Version": "1",
        "X-Bridge-Key-Id": settings.gz_bridge_key_id or "tokyo-v1",
        "X-Bridge-Timestamp": ts,
        "X-Bridge-Nonce": nonce,
        "X-Bridge-Actor": actor,
        "X-Bridge-Signature": sig,
        "User-Agent": "Artdon-Tokyo-Bridge/1.0",
    }
    return headers, nonce


async def bridge_request(
    method: str,
    path: str,
    *,
    actor: str,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    binary: bool = False,
    timeout: float | None = None,
) -> dict[str, Any]:
    if not is_bridge_configured():
        raise BridgeError(503, "广州安全桥接尚未配置（GZ_BRIDGE_URL / GZ_BRIDGE_SECRET）")
    if not actor:
        raise BridgeError(403, "缺少广州 ERP 操作人身份")

    method_u = method.upper()
    parsed = urllib.parse.urlsplit(settings.gz_bridge_url)
    base_path = parsed.path.rstrip("/")
    clean_path = "/" + path.lstrip("/")
    clean_params = {k: str(v) for k, v in (params or {}).items() if v is not None and str(v) != ""}
    qs = f"?{urllib.parse.urlencode(clean_params)}" if clean_params else ""
    request_uri = f"{base_path}{clean_path}{qs}"
    url = f"{parsed.scheme}://{parsed.netloc}{request_uri}"

    raw_body = b""
    extra_hdrs: dict[str, str] = {}
    if json_body is not None:
        raw_body = json.dumps(json_body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        extra_hdrs["Content-Type"] = "application/json; charset=utf-8"

    max_tries = 2 if method_u == "GET" else 1
    req_timeout = timeout or settings.gz_bridge_timeout_sec or 20.0
    last_exc: Exception | None = None

    for attempt in range(max_tries):
        headers, nonce = _sign_headers(method_u, request_uri, actor, raw_body)
        headers.update(extra_hdrs)
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=req_timeout) as cli:
                resp = await cli.request(method_u, url, headers=headers, content=raw_body if raw_body else None)
            ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code >= 400:
                msg = resp.text[:240]
                try:
                    msg = str((resp.json() or {}).get("error") or msg)
                except Exception:
                    pass
                _write_audit(method_u, clean_path, actor, resp.status_code, ms, False, msg, nonce)
                raise BridgeError(resp.status_code, f"广州接口返回 {resp.status_code}: {msg}")

            _write_audit(method_u, clean_path, actor, resp.status_code, ms, True, "", nonce)
            if binary:
                return {
                    "content": resp.content,
                    "content_type": resp.headers.get("content-type", "application/octet-stream"),
                    "latency_ms": ms,
                }
            payload = resp.json()
            return {"data": payload.get("data") if isinstance(payload, dict) else payload, "latency_ms": ms}
        except BridgeError:
            raise
        except httpx.TransportError as exc:
            ms = int((time.monotonic() - t0) * 1000)
            _write_audit(method_u, clean_path, actor, 502, ms, False, str(exc), nonce)
            last_exc = exc
            if attempt + 1 < max_tries:
                continue
        except Exception as exc:
            ms = int((time.monotonic() - t0) * 1000)
            _write_audit(method_u, clean_path, actor, 500, ms, False, str(exc), nonce)
            raise BridgeError(502, f"广州通信异常: {exc}") from exc

    raise BridgeError(504, f"广州通信超时或网络中断: {last_exc}")


async def gz_health(actor: str) -> dict[str, Any]:
    return await bridge_request("GET", "/health", actor=actor, timeout=10.0)


async def gz_search_customers(actor: str, *, q: str = "", country: str = "", level: str = "", limit: int = 20) -> dict[str, Any]:
    return await bridge_request("GET", "/crm/customers", actor=actor, params={"q": q, "country": country, "level": level, "limit": limit})


async def gz_get_customer(actor: str, id_or_code: str) -> dict[str, Any]:
    return await bridge_request("GET", f"/crm/customers/{urllib.parse.quote(str(id_or_code), safe='')}", actor=actor)


async def gz_supplier_params(actor: str) -> dict[str, Any]:
    return await bridge_request("GET", "/suppliers/params", actor=actor)


async def gz_search_suppliers(actor: str, payload: dict[str, Any]) -> dict[str, Any]:
    return await bridge_request("POST", "/suppliers/search", actor=actor, json_body=payload)


async def gz_get_supplier_doc(actor: str, version_id: str) -> dict[str, Any]:
    return await bridge_request("GET", f"/suppliers/documents/{urllib.parse.quote(version_id, safe='')}", actor=actor)


async def gz_extract_candidates(actor: str, payload: dict[str, Any]) -> dict[str, Any]:
    return await bridge_request("POST", "/suppliers/extract-candidates", actor=actor, json_body=payload, timeout=30.0)


async def gz_fetch_supplier_asset(actor: str, version_id: str, kind: str, slot: str) -> dict[str, Any]:
    v = urllib.parse.quote(version_id, safe="")
    k = urllib.parse.quote(kind, safe="")
    s = urllib.parse.quote(slot, safe="")
    return await bridge_request("GET", f"/suppliers/assets/{v}/{k}/{s}", actor=actor, binary=True)


async def gz_visual_search_suppliers(actor: str, payload: dict[str, Any]) -> dict[str, Any]:
    return await bridge_request("POST", "/suppliers/visual-search", actor=actor, json_body=payload, timeout=25.0)


async def gz_fetch_supplier_product_image(actor: str, image_id: str, kind: str = "thumb") -> dict[str, Any]:
    iid = urllib.parse.quote(image_id, safe="")
    return await bridge_request("GET", f"/suppliers/product-images/{iid}", actor=actor, params={"kind": kind}, binary=True)


async def gz_get_quote_rules(actor: str, *, customer_id: str = "") -> dict[str, Any]:
    return await bridge_request("GET", "/quote/rules", actor=actor, params={"customer_id": customer_id} if customer_id else None)


async def gz_reserve_quote_number(actor: str, customer_code: str, prefix: str = "AT") -> dict[str, Any]:
    return await bridge_request("POST", "/quote/reserve-number", actor=actor, json_body={"customer_code": customer_code, "prefix": prefix})


async def gz_sync_quote(actor: str, payload: dict[str, Any]) -> dict[str, Any]:
    return await bridge_request("POST", "/quote/sync", actor=actor, json_body=payload, timeout=30.0)


async def gz_get_quote_sync_status(actor: str, gz_quote_id_or_number: str) -> dict[str, Any]:
    return await bridge_request("GET", f"/quote/sync/{urllib.parse.quote(gz_quote_id_or_number, safe='')}", actor=actor)


async def gz_mail_accounts(actor: str) -> dict[str, Any]:
    return await bridge_request("GET", "/mail/accounts", actor=actor)


async def gz_mail_send(actor: str, payload: dict[str, Any]) -> dict[str, Any]:
    req_t = max(60.0, float(settings.gz_bridge_timeout_sec or 20.0))
    return await bridge_request("POST", "/mail/send", actor=actor, json_body=payload, timeout=req_t)


async def gz_mail_status(actor: str, intent_id: str) -> dict[str, Any]:
    return await bridge_request("GET", f"/mail/status/{urllib.parse.quote(intent_id, safe='')}", actor=actor)


async def gz_mail_record_sync(actor: str, payload: dict[str, Any]) -> dict[str, Any]:
    return await bridge_request("POST", "/mail/record-sync", actor=actor, json_body=payload, timeout=30.0)


async def gz_mail_inbox(
    actor: str, *, account_id: str = "", q: str = "", since: str = "", limit: int = 20
) -> dict[str, Any]:
    params: dict[str, Any] = {"limit": max(1, min(50, int(limit)))}
    if account_id:
        params["account_id"] = account_id
    if q:
        params["q"] = q
    if since:
        params["since"] = since
    return await bridge_request("GET", "/mail/inbox", actor=actor, params=params)


async def gz_sync_followup(actor: str, payload: dict[str, Any]) -> dict[str, Any]:
    return await bridge_request("POST", "/followup/sync", actor=actor, json_body=payload, timeout=30.0)


async def gz_verify_followup(actor: str, gz_quote_id: str) -> dict[str, Any]:
    return await bridge_request("GET", f"/followup/quote/{urllib.parse.quote(gz_quote_id, safe='')}", actor=actor)


async def gz_order_one_click_import(actor: str, payload: dict[str, Any]) -> dict[str, Any]:
    return await bridge_request("POST", "/order/one-click-import", actor=actor, json_body=payload, timeout=30.0)


async def gz_order_import_status(actor: str, handoff_uid: str) -> dict[str, Any]:
    return await bridge_request("GET", f"/order/import-status/{urllib.parse.quote(handoff_uid, safe='')}", actor=actor)


def bridge_audit_summary(limit: int = 30) -> dict[str, Any]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT id, direction, method, endpoint, actor, status_code, latency_ms, ok, error, created_at
               FROM wf_bridge_audit_logs ORDER BY id DESC LIMIT %s""",
            (max(1, min(100, int(limit))),),
        )
        logs = cur.fetchall()
        cur.execute(
            """SELECT COUNT(*) AS total,
                      COALESCE(SUM(CASE WHEN ok THEN 1 ELSE 0 END), 0) AS ok_cnt,
                      COALESCE(ROUND(AVG(latency_ms))::int, 0) AS avg_ms
               FROM wf_bridge_audit_logs WHERE created_at >= NOW() - INTERVAL '24 hours'"""
        )
        stat = dict(cur.fetchone() or {})
        cur.execute("SELECT status, COUNT(*) AS cnt FROM wf_gz_sync_outbox GROUP BY status")
        outbox = {r["status"]: int(r["cnt"]) for r in cur.fetchall()}
    return {"logs": logs, "stats_24h": stat, "outbox_counts": outbox}


def build_supplier_query_from_req(req_json: dict[str, Any], raw_text: str = "") -> dict[str, Any]:
    """Convert structured Requirement Agent output into deterministic Guangzhou supplier search filters."""
    from .gz_third_party_lookup import extract_model_tokens

    items = req_json.get("items") if isinstance(req_json.get("items"), list) else []
    item = items[0] if items and isinstance(items[0], dict) else {}
    raw_models = " ".join(
        str(x or "") for x in (item.get("model"), item.get("supplier_model"), item.get("model_code"), req_json.get("model_code"), raw_text)
    )
    models = extract_model_tokens(raw_models)
    if models:
        return {"q": " ".join(models[:4]), "params": {}, "limit": 8}

    params: dict[str, Any] = {}
    q_parts: list[str] = []

    if item.get("category"):
        q_parts.append(str(item["category"]).strip())

    def _num(val: Any) -> float | None:
        if isinstance(val, (int, float)):
            return float(val)
        m = re.search(r"-?\d+(?:\.\d+)?", str(val or ""))
        return float(m.group(0)) if m else None

    cutout = _num(item.get("cutout_mm"))
    if cutout and cutout > 0:
        params["cutout_mm"] = [round(max(1.0, cutout - 5.0), 1), round(cutout + 5.0, 1)]
        q_parts.append(f"{int(cutout) if cutout.is_integer() else cutout}mm")

    power = _num(item.get("power_w"))
    if power and power > 0:
        params["power_w"] = [round(max(0.5, power - 3.0), 1), round(power + 3.0, 1)]

    beam = _num(item.get("beam_angle"))
    if beam and beam > 0:
        params["beam_deg"] = [round(max(1.0, beam - 6.0), 1), round(beam + 6.0, 1)]

    q = " ".join(p for p in q_parts if p).strip()
    if not q:
        q = raw_text[:60].strip()
    return {"q": q, "params": params, "limit": 8}
