"""Stage 9 real-time telemetry, 10-bucket Task Center queries, and cost/performance analytics (PostgreSQL-backed)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo
from .db import pool

_TZ = ZoneInfo("Asia/Shanghai")

_BUCKET_SQL: dict[str, str] = {
    "all": "TRUE",
    "mine": "t.created_by = %s",
    "running": "t.status IN ('running', 'queued')",
    "waiting_approval": "t.status = 'waiting_approval'",
    "pending_email": "EXISTS (SELECT 1 FROM wf_email_tasks e WHERE e.task_id=t.id AND e.status IN ('draft','pending_review','approved','queued'))",
    "pending_gz_sync": (
        "(EXISTS (SELECT 1 FROM wf_quotations q WHERE q.task_id=t.id AND q.gz_sync_status IN ('not_synced','pending','failed'))"
        " OR EXISTS (SELECT 1 FROM wf_gz_sync_outbox o WHERE o.task_id=t.id AND o.status IN ('pending','syncing','failed')))"
    ),
    "done": "t.status = 'done'",
    "failed": "t.status = 'failed'",
    "paused": "t.status = 'paused'",
    "cancelled": "t.status = 'cancelled'",
}


def get_task_buckets(actor: str) -> dict[str, int]:
    """Return real counts for all 10 Task Center filter buckets."""
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT
                 COUNT(*) AS all,
                 COUNT(*) FILTER (WHERE t.created_by = %s) AS mine,
                 COUNT(*) FILTER (WHERE t.status IN ('running','queued')) AS running,
                 COUNT(*) FILTER (WHERE t.status = 'waiting_approval') AS waiting_approval,
                 COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM wf_email_tasks e WHERE e.task_id=t.id AND e.status IN ('draft','pending_review','approved','queued'))) AS pending_email,
                 COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM wf_quotations q WHERE q.task_id=t.id AND q.gz_sync_status IN ('not_synced','pending','failed'))
                                     OR EXISTS (SELECT 1 FROM wf_gz_sync_outbox o WHERE o.task_id=t.id AND o.status IN ('pending','syncing','failed'))) AS pending_gz_sync,
                 COUNT(*) FILTER (WHERE t.status = 'done') AS done,
                 COUNT(*) FILTER (WHERE t.status = 'failed') AS failed,
                 COUNT(*) FILTER (WHERE t.status = 'paused') AS paused,
                 COUNT(*) FILTER (WHERE t.status = 'cancelled') AS cancelled
               FROM wf_tasks t""",
            (actor or "admin",),
        )
        row = dict(cur.fetchone() or {})
    return {k: int(row.get(k) or 0) for k in _BUCKET_SQL}


def list_tasks_filtered(
    bucket: str = "all", actor: str = "", customer: str = "", agent_key: str = "",
    trigger: str = "", date_from: str = "", date_to: str = "", q_txt: str = "", limit: int = 50,
) -> list[dict[str, Any]]:
    """Query tasks across 10 buckets with customer, agent, trigger, date, and keyword filters."""
    b_key = bucket if bucket in _BUCKET_SQL else "all"
    where, args = [_BUCKET_SQL[b_key]], ([] if b_key != "mine" else [actor or "admin"])
    if customer.strip():
        where.append("(t.customer_name ILIKE %s OR t.gz_customer_code ILIKE %s)")
        cp = f"%{customer.strip()}%"
        args += [cp, cp]
    if agent_key.strip():
        where.append("EXISTS (SELECT 1 FROM wf_task_nodes n WHERE n.task_id=t.id AND n.agent_key=%s)")
        args.append(agent_key.strip())
    if trigger.strip():
        where.append("t.trigger_type = %s")
        args.append(trigger.strip())
    if date_from.strip():
        where.append("(t.created_at AT TIME ZONE 'Asia/Shanghai')::date >= %s::date")
        args.append(date_from.strip())
    if date_to.strip():
        where.append("(t.created_at AT TIME ZONE 'Asia/Shanghai')::date <= %s::date")
        args.append(date_to.strip())
    if q_txt.strip():
        where.append("(t.title ILIKE %s OR t.customer_name ILIKE %s OR t.task_uid ILIKE %s)")
        qp = f"%{q_txt.strip()}%"
        args += [qp, qp, qp]
    args.append(max(1, min(100, int(limit))))
    sql = f"""
        SELECT t.*,
               (SELECT COUNT(*) FROM wf_task_nodes n WHERE n.task_id=t.id) AS total_nodes,
               (SELECT COUNT(*) FROM wf_task_nodes n WHERE n.task_id=t.id AND n.status='done') AS done_nodes,
               COALESCE((SELECT n.agent_key FROM wf_task_nodes n WHERE n.task_id=t.id AND n.step_no=t.current_step_no LIMIT 1), '') AS active_agent_key,
               CASE WHEN t.started_at IS NOT NULL
                    THEN ROUND(EXTRACT(EPOCH FROM COALESCE(t.finished_at, NOW()) - t.started_at)::numeric, 1)::float
                    ELSE 0.0 END AS elapsed_s
        FROM wf_tasks t
        WHERE {' AND '.join(where)}
        ORDER BY t.id DESC LIMIT %s"""
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(sql, tuple(args))
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        r["total_cost_usd"] = round(float(r.get("total_cost_usd") or 0), 6)
    return rows


def get_live_monitor_snapshot(actor: str) -> dict[str, Any]:
    """Return real-time state, active task binding, daily usage & stream events for all 12 Agents."""
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM wf_agents ORDER BY priority DESC, agent_key")
        agents = [dict(r) for r in cur.fetchall()]
        cur.execute("""
            SELECT DISTINCT ON (n.agent_key)
                   n.agent_key, n.task_id, n.step_no, n.status AS node_status, n.model, n.started_at,
                   t.task_uid, t.title AS task_title, t.status AS task_status,
                   EXTRACT(EPOCH FROM NOW() - COALESCE(n.started_at, n.updated_at))::int AS elapsed_s
            FROM wf_task_nodes n
            JOIN wf_tasks t ON t.id = n.task_id
            WHERE n.status IN ('running','waiting_approval','retrying','syncing','failed')
            ORDER BY n.agent_key, CASE n.status WHEN 'running' THEN 1 WHEN 'retrying' THEN 2 WHEN 'syncing' THEN 3 WHEN 'waiting_approval' THEN 4 ELSE 5 END, n.updated_at DESC
        """)
        live_map = {r["agent_key"]: dict(r) for r in cur.fetchall()}
        cur.execute("""
            SELECT agent_key, COUNT(*) AS today_calls, COUNT(*) FILTER (WHERE ok) AS today_ok_calls,
                   COALESCE(SUM(tokens_in + tokens_out + thoughts_tokens), 0)::bigint AS today_tokens,
                   COALESCE(SUM(cost_usd), 0)::float AS today_cost_usd,
                   COALESCE(AVG(latency_ms) FILTER (WHERE ok), 0)::int AS avg_latency_ms
            FROM wf_model_calls
            WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date
            GROUP BY agent_key
        """)
        day_map = {r["agent_key"]: dict(r) for r in cur.fetchall()}
        cur.execute("""
            SELECT id, entity_id, event_type, message, payload_json, created_at
            FROM workflow_events WHERE scene = 'orch' ORDER BY id DESC LIMIT 40
        """)
        events = [dict(r) for r in cur.fetchall()]

    cards: list[dict[str, Any]] = []
    for ag in agents:
        k = ag["agent_key"]
        lv = live_map.get(k) or {}
        ds = day_map.get(k) or {}
        budget = float(ag.get("daily_budget_usd") or 0)
        today_cost = round(float(ds.get("today_cost_usd") or 0), 6)
        calls_n = int(ds.get("today_calls") or 0)
        ok_n = int(ds.get("today_ok_calls") or 0)
        live_st = "disabled" if not ag.get("enabled", True) else (lv.get("node_status") or "idle")
        cards.append({
            "agent_key": k, "name": ag["name"], "role_desc": ag["role_desc"], "enabled": bool(ag.get("enabled", True)),
            "modality": ag.get("modality", "text"), "complexity": ag.get("complexity", "medium"),
            "primary_provider": ag.get("primary_provider", ""), "primary_model": ag.get("primary_model", ""),
            "live_status": live_st, "current_task_id": lv.get("task_id"), "current_task_uid": lv.get("task_uid") or "",
            "current_task_title": lv.get("task_title") or "", "current_step_no": lv.get("step_no"),
            "current_model": lv.get("model") or ag.get("primary_model") or "", "elapsed_s": int(lv.get("elapsed_s") or 0),
            "today_calls": calls_n, "today_tokens": int(ds.get("today_tokens") or 0), "today_cost_usd": today_cost,
            "daily_budget_usd": budget, "budget_pct": round((today_cost / budget) * 100.0, 1) if budget > 0 else 0.0,
            "success_rate_pct": round(ok_n * 100.0 / calls_n, 1) if calls_n else 100.0, "avg_latency_ms": int(ds.get("avg_latency_ms") or 0),
        })
    return {"agents_live": cards, "recent_events": events, "task_buckets": get_task_buckets(actor)}


def get_cost_and_performance_report(days: int = 14) -> dict[str, Any]:
    """Compute all Section 24 KPIs, 14-day daily trend, per-model/agent cost, and budget alerts."""
    n_days = max(3, min(30, int(days)))
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*) FILTER (WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date) AS today_tasks,
                   COUNT(*) FILTER (WHERE status = 'running') AS running_tasks,
                   COUNT(*) FILTER (WHERE status = 'waiting_approval') AS waiting_tasks,
                   COUNT(*) FILTER (WHERE status = 'done') AS done_tasks,
                   COUNT(*) FILTER (WHERE status = 'failed') AS failed_tasks,
                   COALESCE(AVG(EXTRACT(EPOCH FROM finished_at - started_at)) FILTER (WHERE started_at IS NOT NULL AND finished_at IS NOT NULL), 0)::float AS avg_task_duration_s
            FROM wf_tasks""")
        tk = dict(cur.fetchone() or {})
        cur.execute("""
            SELECT COUNT(*) AS active_nodes, COUNT(DISTINCT agent_key) AS running_agents
            FROM wf_task_nodes WHERE status IN ('running','retrying','syncing')""")
        nd = dict(cur.fetchone() or {})
        cur.execute("""
            SELECT COALESCE(SUM(tokens_in + tokens_out + thoughts_tokens) FILTER (WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date), 0)::bigint AS today_tokens,
                   COALESCE(SUM(cost_usd) FILTER (WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date), 0)::float AS today_cost_usd,
                   COALESCE(SUM(cost_usd) FILTER (WHERE date_trunc('month', created_at AT TIME ZONE 'Asia/Shanghai') = date_trunc('month', NOW() AT TIME ZONE 'Asia/Shanghai')), 0)::float AS month_cost_usd,
                   COALESCE(AVG(latency_ms) FILTER (WHERE ok), 0)::int AS avg_latency_ms,
                   COUNT(*) AS total_calls, COUNT(*) FILTER (WHERE ok) AS ok_calls
            FROM wf_model_calls""")
        cs = dict(cur.fetchone() or {})
        cur.execute("""
            SELECT (SELECT COUNT(*) FROM wf_quotations) AS quote_cnt,
                   COALESCE((SELECT SUM(cost_usd) FROM wf_model_calls WHERE task_id IN (SELECT DISTINCT task_id FROM wf_quotations WHERE task_id IS NOT NULL)), 0)::float AS quote_ai_cost,
                   (SELECT COUNT(DISTINCT task_id) FROM wf_model_calls WHERE task_id IS NOT NULL AND agent_key IN ('product_search','product_matching','product_data')) AS src_cnt,
                   COALESCE((SELECT SUM(cost_usd) FROM wf_model_calls WHERE agent_key IN ('product_search','product_matching','product_data')), 0)::float AS src_ai_cost""")
        unit_r = dict(cur.fetchone() or {})
        cur.execute("SELECT COUNT(*) FILTER (WHERE status='sent') AS sent_n, COUNT(*) FILTER (WHERE status='failed') AS fail_n FROM wf_email_tasks")
        em_r = dict(cur.fetchone() or {})
        cur.execute("SELECT COUNT(*) FILTER (WHERE status='acked') AS ack_n, COUNT(*) FILTER (WHERE status='failed') AS fail_n FROM wf_gz_sync_outbox")
        sy_r = dict(cur.fetchone() or {})
        cur.execute("SELECT daily_budget_usd, monthly_budget_usd FROM wf_model_policies WHERE policy_key='global_budget'")
        gb = dict(cur.fetchone() or {"daily_budget_usd": 15.0, "monthly_budget_usd": 250.0})
        cur.execute("""
            SELECT provider, model, COUNT(*) AS calls, COUNT(*) FILTER (WHERE ok) AS ok_calls,
                   COALESCE(SUM(tokens_in + tokens_out + thoughts_tokens), 0)::bigint AS tokens,
                   COALESCE(SUM(cost_usd), 0)::float AS cost_usd, COALESCE(AVG(latency_ms), 0)::int AS avg_ms
            FROM wf_model_calls GROUP BY 1, 2 ORDER BY cost_usd DESC, calls DESC LIMIT 20""")
        by_model = [dict(r) for r in cur.fetchall()]
        cur.execute("""
            SELECT a.agent_key, a.name, a.daily_budget_usd::float AS daily_budget_usd,
                   COUNT(c.id) AS calls, COUNT(c.id) FILTER (WHERE c.ok) AS ok_calls,
                   COALESCE(SUM(c.tokens_in + c.tokens_out + c.thoughts_tokens), 0)::bigint AS tokens,
                   COALESCE(SUM(c.cost_usd), 0)::float AS total_cost_usd,
                   COALESCE(SUM(c.cost_usd) FILTER (WHERE (c.created_at AT TIME ZONE 'Asia/Shanghai')::date = (NOW() AT TIME ZONE 'Asia/Shanghai')::date), 0)::float AS today_cost_usd
            FROM wf_agents a LEFT JOIN wf_model_calls c ON c.agent_key = a.agent_key
            GROUP BY a.agent_key, a.name, a.daily_budget_usd ORDER BY total_cost_usd DESC, calls DESC""")
        by_agent = [dict(r) for r in cur.fetchall()]
        cur.execute("""
            SELECT TO_CHAR((created_at AT TIME ZONE 'Asia/Shanghai')::date, 'YYYY-MM-DD') AS day,
                   COUNT(*) AS calls, COALESCE(SUM(tokens_in + tokens_out + thoughts_tokens), 0)::bigint AS tokens,
                   COALESCE(SUM(cost_usd), 0)::float AS cost_usd
            FROM wf_model_calls
            WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date >= ((NOW() AT TIME ZONE 'Asia/Shanghai')::date - (%s * INTERVAL '1 day'))
            GROUP BY 1 ORDER BY 1""", (n_days - 1,))
        trend_map = {r["day"]: dict(r) for r in cur.fetchall()}

    today_d = datetime.now(_TZ).date()
    trend = [{
        "day": (d := (today_d - timedelta(days=i)).isoformat()),
        "calls": int((trend_map.get(d) or {}).get("calls") or 0),
        "tokens": int((trend_map.get(d) or {}).get("tokens") or 0),
        "cost_usd": round(float((trend_map.get(d) or {}).get("cost_usd") or 0), 6),
    } for i in range(n_days - 1, -1, -1)]

    pct = lambda ok, bad: round(ok * 100.0 / (ok + bad), 1) if (ok + bad) > 0 else 100.0
    g_day, g_mon = float(gb.get("daily_budget_usd") or 15.0), float(gb.get("monthly_budget_usd") or 250.0)
    td_cost, mo_cost = round(float(cs.get("today_cost_usd") or 0), 6), round(float(cs.get("month_cost_usd") or 0), 6)
    alerts = [{"scope": ag["name"], "today_cost_usd": round(ag["today_cost_usd"], 4), "limit_usd": ag["daily_budget_usd"]}
              for ag in by_agent if ag["daily_budget_usd"] > 0 and ag["today_cost_usd"] >= 0.8 * ag["daily_budget_usd"]]
    if g_day > 0 and td_cost >= 0.8 * g_day:
        alerts.insert(0, {"scope": "全局日预算", "today_cost_usd": td_cost, "limit_usd": g_day})
    q_cnt, s_cnt = int(unit_r.get("quote_cnt") or 0), int(unit_r.get("src_cnt") or 0)
    return {
        "kpis": {
            "today_tasks": int(tk.get("today_tasks") or 0), "running_agents": int(nd.get("running_agents") or 0),
            "active_nodes": int(nd.get("active_nodes") or 0), "waiting_tasks": int(tk.get("waiting_tasks") or 0),
            "today_tokens": int(cs.get("today_tokens") or 0), "today_cost_usd": td_cost, "month_cost_usd": mo_cost,
            "global_daily_budget_usd": g_day, "global_monthly_budget_usd": g_mon,
            "avg_cost_per_quote_usd": round(float(unit_r.get("quote_ai_cost") or 0) / q_cnt, 5) if q_cnt else 0.0,
            "avg_cost_per_sourcing_usd": round(float(unit_r.get("src_ai_cost") or 0) / s_cnt, 5) if s_cnt else 0.0,
            "avg_task_duration_s": round(float(tk.get("avg_task_duration_s") or 0), 1),
            "task_success_rate_pct": pct(int(tk.get("done_tasks") or 0), int(tk.get("failed_tasks") or 0)),
            "email_success_rate_pct": pct(int(em_r.get("sent_n") or 0), int(em_r.get("fail_n") or 0)),
            "gz_sync_success_rate_pct": pct(int(sy_r.get("ack_n") or 0), int(sy_r.get("fail_n") or 0)),
            "call_success_rate_pct": pct(int(cs.get("ok_calls") or 0), int(cs.get("total_calls") or 0) - int(cs.get("ok_calls") or 0)),
            "avg_latency_ms": int(cs.get("avg_latency_ms") or 0),
        },
        "by_model": by_model, "by_agent": by_agent, "daily_trend": trend, "budget_alerts": alerts,
    }


def list_recent_model_calls(agent_key: str = "", provider: str = "", ok_filter: str = "", limit: int = 60) -> list[dict[str, Any]]:
    """Query recent real wf_model_calls joined with wf_tasks metadata."""
    where, args = ["TRUE"], []
    if agent_key.strip():
        where.append("c.agent_key = %s"); args.append(agent_key.strip())
    if provider.strip():
        where.append("c.provider = %s"); args.append(provider.strip())
    if ok_filter in ("true", "false"):
        where.append("c.ok = %s"); args.append(ok_filter == "true")
    args.append(max(1, min(150, int(limit))))
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"""SELECT c.*, COALESCE(t.task_uid, '') AS task_uid, COALESCE(t.title, '') AS task_title
                FROM wf_model_calls c LEFT JOIN wf_tasks t ON t.id = c.task_id
                WHERE {' AND '.join(where)} ORDER BY c.id DESC LIMIT %s""",
            tuple(args),
        )
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        r["cost_usd"] = round(float(r.get("cost_usd") or 0), 6)
    return rows
