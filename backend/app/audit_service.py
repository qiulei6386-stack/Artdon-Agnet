"""Audit logging service: additive schema migration, redaction, diffing, snapshots, query API, and CSV export."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
from typing import Any
from .audit_catalog import ACTION_LABELS, CATEGORY_LABELS, FIELD_LABELS, MODULE_LABELS, SNAPSHOT_SPECS

_SECRET_RE = re.compile(r"(password|passwd|smtp_pass|imap_pass|pass_enc|secret|token|api_key|apikey|credential|totp|recovery|authorization|private_key)", re.I)
_BIN_KEY_RE = re.compile(r"(image_b64|file_b64|content_b64|data_url|avatar_b64)", re.I)
_SKIP_DIFF_KEYS = {"updated_at", "created_at", "last_login_at", "token_version"}


def ensure_audit_schema() -> None:
    """Add structured audit columns, indexes, and normalize historical rows safely."""
    from .db import pool
    ddls = (
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS user_id INT",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS actor_name TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS category TEXT NOT NULL DEFAULT 'auth'",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS module TEXT NOT NULL DEFAULT 'system'",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS method TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS path TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS status_code INT NOT NULL DEFAULT 200",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS resource_type TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS resource_id TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS before_json JSONB",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS after_json JSONB",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS diff_json JSONB",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS user_agent TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE auth_audit_logs ADD COLUMN IF NOT EXISTS duration_ms INT NOT NULL DEFAULT 0",
        "CREATE INDEX IF NOT EXISTS idx_audit_actor_time ON auth_audit_logs (actor, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_audit_cat_time ON auth_audit_logs (category, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_audit_mod_time ON auth_audit_logs (module, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_audit_created_at ON auth_audit_logs (created_at DESC)",
    )
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for ddl in ddls:
                cur.execute(ddl)
            cur.execute("UPDATE auth_audit_logs SET category='create' WHERE category='auth' AND action='user_create'")
            cur.execute("UPDATE auth_audit_logs SET category='update' WHERE category='auth' AND action IN ('user_patch','user_reset_2fa','user_reset_password','role_perms_update','role_perms_reset','erp_users_sync')")
            cur.execute(
                """UPDATE auth_audit_logs a SET user_id = u.id, actor_name = COALESCE(NULLIF(u.display_name,''), u.username)
                   FROM users u WHERE a.user_id IS NULL AND lower(a.actor) = lower(u.username)"""
            )
        conn.commit()


def sanitize_data(obj: Any, depth: int = 0) -> Any:
    if depth >= 4:
        return "[...]"
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in list(obj.items())[:40]:
            ks = str(k)
            if _SECRET_RE.search(ks):
                out[ks] = "***" if v not in (None, "", False, []) else ""
            elif _BIN_KEY_RE.search(ks):
                out[ks] = "[binary]" if v else ""
            else:
                out[ks] = sanitize_data(v, depth + 1)
        return out
    if isinstance(obj, (list, tuple)):
        return [sanitize_data(x, depth + 1) for x in obj[:20]]
    if isinstance(obj, (dt.datetime, dt.date)):
        return obj.isoformat()
    if isinstance(obj, str):
        if obj.startswith("data:image/") or (len(obj) > 500 and ";base64," in obj[:80]):
            return "[binary]"
        return obj[:240] + ("…" if len(obj) > 240 else "")
    if isinstance(obj, (int, float, bool)) or obj is None:
        return obj
    s = str(obj)
    return s[:240] + ("…" if len(s) > 240 else "")


def _fmt_val(v: Any) -> str:
    if v is None or v == "":
        return "(空)"
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, (dict, list)):
        s = json.dumps(v, ensure_ascii=False)
        return s[:60] + ("…" if len(s) > 60 else "")
    s = str(v)
    return s[:60] + ("…" if len(s) > 60 else "")


def compute_diff(before: dict[str, Any] | None, after: dict[str, Any] | None) -> list[dict[str, Any]]:
    b = before or {}
    a = after or {}
    keys = [k for k in dict.fromkeys(list(b.keys()) + list(a.keys())) if k not in _SKIP_DIFF_KEYS]
    diffs: list[dict[str, Any]] = []
    for k in keys:
        bv, av = b.get(k), a.get(k)
        if bv != av:
            diffs.append({"field": k, "label": FIELD_LABELS.get(k, k), "before": sanitize_data(bv), "after": sanitize_data(av)})
    return diffs[:40]


def format_diff_summary(diffs: list[dict[str, Any]], max_len: int = 240) -> str:
    parts = [f"{d.get('label') or d.get('field')}: {_fmt_val(d.get('before'))} → {_fmt_val(d.get('after'))}" for d in diffs[:8]]
    if len(diffs) > 8:
        parts.append(f"等 {len(diffs)} 项变更")
    text = "；".join(parts)
    return text[:max_len] + ("…" if len(text) > max_len else "")


def fetch_snapshot(spec_key: str | None, res_id: str = "", user_id: int | None = None) -> tuple[str, dict[str, Any] | None]:
    if not spec_key or spec_key not in SNAPSHOT_SPECS:
        return "", None
    spec = SNAPSHOT_SPECS[spec_key]
    cols_sql = ", ".join(spec["cols"])
    try:
        from .db import pool
        with pool.connection() as conn:
            with conn.cursor() as cur:
                if spec.get("singleton"):
                    cur.execute(f"SELECT {cols_sql} FROM {spec['table']} ORDER BY id ASC LIMIT 1")
                else:
                    if not res_id:
                        return "", None
                    pk_val: Any = int(res_id) if spec.get("int_pk") and str(res_id).isdigit() else res_id
                    if spec.get("int_pk") and not str(res_id).isdigit():
                        return "", None
                    if spec.get("user_id_col") and user_id:
                        cur.execute(f"SELECT {cols_sql} FROM {spec['table']} WHERE {spec['pk']} = %s AND {spec['user_id_col']} = %s LIMIT 1", (pk_val, int(user_id)))
                    else:
                        cur.execute(f"SELECT {cols_sql} FROM {spec['table']} WHERE {spec['pk']} = %s LIMIT 1", (pk_val,))
                row = cur.fetchone()
        if not row:
            return "", None
        snap = sanitize_data(dict(row))
        lbl = str(row.get(spec.get("label", "")) or res_id or "")[:80]
        return lbl, snap
    except Exception:
        return "", None


def _to_json(val: Any) -> str | None:
    if val is None:
        return None
    return json.dumps(sanitize_data(val) if not isinstance(val, list) else val[:40], ensure_ascii=False, default=str)


def write_audit(
    actor: str, action: str, target: str = "", ip: str = "", ok: bool = True, detail: str = "", *,
    user_id: int | None = None, actor_name: str = "", category: str = "auth", module: str = "system",
    method: str = "", path: str = "", status_code: int = 200, resource_type: str = "", resource_id: str = "",
    before_json: Any = None, after_json: Any = None, diff_json: Any = None, user_agent: str = "", duration_ms: int = 0,
) -> None:
    try:
        from .db import pool
        with pool.connection() as conn:
            with conn.cursor() as cur:
                uid, aname = user_id, actor_name
                if (uid is None or not aname) and actor:
                    cur.execute("SELECT id, display_name, username FROM users WHERE lower(username) = lower(%s) LIMIT 1", (actor[:80],))
                    u = cur.fetchone()
                    if u:
                        uid = uid if uid is not None else int(u["id"])
                        aname = aname or u["display_name"] or u["username"]
                cur.execute(
                    """INSERT INTO auth_audit_logs
                       (actor, user_id, actor_name, category, module, action, target, ip, ok, detail,
                        method, path, status_code, resource_type, resource_id, before_json, after_json, diff_json, user_agent, duration_ms)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s)""",
                    (
                        actor[:80], uid, (aname or actor)[:80], (category or "auth")[:20], (module or "system")[:30],
                        action[:60], (target or "")[:120], (ip or "")[:64], bool(ok), (detail or "")[:400],
                        (method or "")[:10], (path or "")[:200], int(status_code or 200), (resource_type or "")[:40],
                        str(resource_id or "")[:80], _to_json(before_json), _to_json(after_json),
                        json.dumps(diff_json[:40], ensure_ascii=False, default=str) if isinstance(diff_json, list) else None,
                        (user_agent or "")[:240], int(duration_ms or 0),
                    ),
                )
            conn.commit()
    except Exception:
        pass


def _build_where(actor: str, category: str, module: str, ok: str, q: str, date_from: str, date_to: str) -> tuple[str, list[Any]]:
    conds: list[str] = ["1=1"]
    params: list[Any] = []
    if actor:
        conds.append("lower(actor) = lower(%s)")
        params.append(actor.strip())
    if category:
        conds.append("category = %s")
        params.append(category.strip())
    if module:
        conds.append("module = %s")
        params.append(module.strip())
    if ok in ("true", "false", "1", "0"):
        conds.append("ok = %s")
        params.append(ok in ("true", "1"))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_from or ""):
        conds.append("created_at >= (%s || ' 00:00:00+08')::timestamptz")
        params.append(date_from)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_to or ""):
        conds.append("created_at < ((%s::date + 1)::text || ' 00:00:00+08')::timestamptz")
        params.append(date_to)
    if q and q.strip():
        like = f"%{q.strip()}%"
        conds.append("(actor ILIKE %s OR actor_name ILIKE %s OR target ILIKE %s OR detail ILIKE %s OR action ILIKE %s OR path ILIKE %s OR ip ILIKE %s)")
        params.extend([like] * 7)
    return " AND ".join(conds), params


def _enrich(row: dict[str, Any]) -> dict[str, Any]:
    row["action_label"] = ACTION_LABELS.get(row.get("action") or "", row.get("action") or "")
    row["category_label"] = CATEGORY_LABELS.get(row.get("category") or "", row.get("category") or "")
    row["module_label"] = MODULE_LABELS.get(row.get("module") or "", row.get("module") or "")
    return row


def query_audit_logs(
    *, actor: str = "", category: str = "", module: str = "", ok: str = "", q: str = "",
    date_from: str = "", date_to: str = "", page: int = 1, page_size: int = 40,
) -> dict[str, Any]:
    page = max(1, int(page))
    page_size = max(10, min(200, int(page_size)))
    where_sql, params = _build_where(actor, category, module, ok, q, date_from, date_to)
    sum_where, sum_params = _build_where(actor, "", module, "", q, date_from, date_to)
    from .db import pool
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS cnt FROM auth_audit_logs WHERE {where_sql}", params)
            total = int(cur.fetchone()["cnt"])
            cur.execute(f"SELECT * FROM auth_audit_logs WHERE {where_sql} ORDER BY id DESC LIMIT %s OFFSET %s", params + [page_size, (page - 1) * page_size])
            items = [_enrich(r) for r in cur.fetchall()]
            cur.execute(
                f"""SELECT COUNT(*) AS total,
                           COUNT(*) FILTER (WHERE category='auth') AS auth,
                           COUNT(*) FILTER (WHERE category='create') AS create_cnt,
                           COUNT(*) FILTER (WHERE category='update') AS update_cnt,
                           COUNT(*) FILTER (WHERE category='delete') AS delete_cnt,
                           COUNT(*) FILTER (WHERE category='action') AS action_cnt,
                           COUNT(*) FILTER (WHERE NOT ok) AS failed,
                           COUNT(*) FILTER (WHERE created_at >= date_trunc('day', NOW() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai') AS today
                    FROM auth_audit_logs WHERE {sum_where}""",
                sum_params,
            )
            s = cur.fetchone() or {}
            cur.execute(
                """SELECT u.id, u.username, u.display_name, u.role, u.status, u.last_login_at,
                          COUNT(a.id) AS total_events,
                          COUNT(a.id) FILTER (WHERE a.category='update') AS edits_count,
                          COUNT(a.id) FILTER (WHERE a.category='delete') AS deletes_count,
                          COUNT(a.id) FILTER (WHERE a.category='auth' AND a.action IN ('login_ok','2fa_ok','google_ok')) AS logins_count,
                          MAX(a.created_at) AS last_event_at
                   FROM users u
                   LEFT JOIN auth_audit_logs a ON lower(a.actor) = lower(u.username)
                   GROUP BY u.id ORDER BY u.id ASC"""
            )
            actors = cur.fetchall()
    return {
        "items": items, "total": total, "page": page, "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
        "summary": {
            "total": int(s.get("total") or 0), "auth": int(s.get("auth") or 0),
            "create": int(s.get("create_cnt") or 0), "update": int(s.get("update_cnt") or 0),
            "delete": int(s.get("delete_cnt") or 0), "action": int(s.get("action_cnt") or 0),
            "failed": int(s.get("failed") or 0), "today": int(s.get("today") or 0),
        },
        "actors": actors,
    }


def query_my_audit_logs(username: str, category: str = "", page: int = 1, page_size: int = 20) -> dict[str, Any]:
    page = max(1, int(page))
    page_size = max(5, min(100, int(page_size)))
    where_sql, params = _build_where(username, category, "", "", "", "", "")
    from .db import pool
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS cnt FROM auth_audit_logs WHERE {where_sql}", params)
            total = int(cur.fetchone()["cnt"])
            cur.execute(f"SELECT * FROM auth_audit_logs WHERE {where_sql} ORDER BY id DESC LIMIT %s OFFSET %s", params + [page_size, (page - 1) * page_size])
            items = [_enrich(r) for r in cur.fetchall()]
    return {"items": items, "total": total, "page": page, "pages": max(1, (total + page_size - 1) // page_size)}


def build_audit_csv(
    *, actor: str = "", category: str = "", module: str = "", ok: str = "", q: str = "", date_from: str = "", date_to: str = ""
) -> str:
    where_sql, params = _build_where(actor, category, module, ok, q, date_from, date_to)
    from .db import pool
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT * FROM auth_audit_logs WHERE {where_sql} ORDER BY id DESC LIMIT 5000", params)
            rows = [_enrich(r) for r in cur.fetchall()]
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow(["时间", "账号", "姓名", "分类", "所属Agent", "操作", "对象", "结果", "变更摘要", "方法", "接口路径", "状态码", "IP", "浏览器"])
    for r in rows:
        ts = r["created_at"].astimezone(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S") if r.get("created_at") else ""
        w.writerow([
            ts, r.get("actor", ""), r.get("actor_name", ""), r.get("category_label", ""), r.get("module_label", ""),
            r.get("action_label", ""), r.get("target", ""), "成功" if r.get("ok") else "失败/拦截",
            r.get("detail", ""), r.get("method", ""), r.get("path", ""), r.get("status_code", ""),
            r.get("ip", ""), r.get("user_agent", ""),
        ])
    return buf.getvalue()
