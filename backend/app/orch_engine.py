"""Orchestrator DAG engine: shared structured task context, human gates, node-level resume/retry, Redis events."""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from typing import Any
from .db import pool
from .events import emit_event
from .model_router import _redis, invoke_model
from .orch_store import get_task_detail, list_agents
from .sourcing_nodes import SOURCING_HANDLERS
from .wf_quote_nodes import QUOTE_HANDLERS
from .wf_email_nodes import EMAIL_HANDLERS
from .wf_followup_nodes import FOLLOWUP_HANDLERS
from .wf_order_nodes import ORDER_HANDLERS

_ACTIVE_TASKS: set[int] = set()

PRESET_FLOWS: dict[str, dict[str, Any]] = {
    "quick_quote_flow": {
        "label": "⚡ 快速报价工作流（多图+芯片/电源文字解析→改价→发广州审核→出PDF/Excel+写信发送）",
        "steps": ["requirement", "quotation", "validation", "sync", "email", "delivery"],
    },
    "sourcing_quote_followup_flow": {
        "label": "阶段7客户回复分析与跟进闭环（选型报价→发信→收件解析→议价换型→CRM/报价跟进/派工回传）",
        "steps": [
            "orchestrator", "requirement", "product_search", "product_matching",
            "product_data", "quotation", "validation", "sync", "email", "delivery", "follow_up",
        ],
    },
    "sourcing_quote_mail_flow": {
        "label": "阶段6报价审核到邮件发送闭环（规划→需求→检索→选型→报价→审核回传→写信→发送广州入档）",
        "steps": [
            "orchestrator", "requirement", "product_search", "product_matching",
            "product_data", "quotation", "validation", "sync", "email", "delivery",
        ],
    },
    "sourcing_quote_sync_flow": {
        "label": "阶段5审核与回传闭环（规划→需求→检索→选型→数据卡→报价→校验审核→回传广州）",
        "steps": ["orchestrator", "requirement", "product_search", "product_matching", "product_data", "quotation", "validation", "sync"],
    },
    "sourcing_quote_flow": {
        "label": "阶段4选型到自动报价校验（规划→需求→检索→选型→数据卡→自动报价→校验）",
        "steps": ["orchestrator", "requirement", "product_search", "product_matching", "product_data", "quotation", "validation"],
    },
    "sourcing_match_flow": {
        "label": "阶段3智能选型闭环（规划 → 需求确认 → 广州检索 → 智能选型对比 → 产品数据卡）",
        "steps": ["orchestrator", "requirement", "product_search", "product_matching", "product_data"],
    },
    "requirement_demo": {
        "label": "阶段2联通闭环（规划 → 需求解析 → 人工确认 → 广州CRM/供应商检索）",
        "steps": ["orchestrator", "requirement", "product_search"],
    },
    "full_sourcing_quote": {
        "label": "完整12步外采报价到订单蓝图（阶段2-8逐步接入真实接口）",
        "steps": [
            "orchestrator", "requirement", "product_search", "product_matching",
            "product_data", "quotation", "validation", "email", "delivery", "sync", "follow_up", "order",
        ],
    },
}


def _parse_json(raw: str) -> dict[str, Any]:
    s = str(raw or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.I).strip()
    try:
        d = json.loads(s)
        return d if isinstance(d, dict) else {"raw": s}
    except Exception:
        m = re.search(r"\{[\s\S]*\}", s)
        if m:
            try:
                d = json.loads(m.group(0))
                return d if isinstance(d, dict) else {"raw": s}
            except Exception:
                pass
    return {"raw_text": s[:1500]}


async def _pub_event(task_id: int, node_step: int, status: str, msg: str) -> None:
    payload = {"task_id": task_id, "step_no": node_step, "status": status, "message": msg, "ts": time.time()}
    try:
        await emit_event("orch", "workflow", task_id, status, msg, payload)
    except Exception:
        pass
    try:
        await _redis().publish("wf:orch:events", json.dumps(payload, ensure_ascii=False))
    except Exception:
        pass


async def _run_orchestrator(task: dict, node: dict, ctx: dict, snap: dict) -> dict[str, Any]:
    ag = snap.get("orchestrator") or {}
    sys_p = ag.get("system_prompt") or "Classify the workflow intent and output strict JSON."
    usr_p = (
        f"用户输入：{task['input_text']}\n指定客户：{task.get('customer_name') or '未指定'}\n"
        f"当前任务流水线：{[n['agent_key'] for n in task.get('nodes') or []]}\n"
        '请输出 JSON：{"intent":"sourcing_quote|product_search|followup|other","summary":"一句话任务规划","has_customer":true,"need_human_gates":["requirement"],"next_agent":"requirement"}'
    )
    res = await invoke_model(
        "orchestrator", sys_p, usr_p,
        task_id=task["id"], node_id=node["id"], complexity=ag.get("complexity") or "high",
        json_mode=True, snapshot=snap,
    )
    if not res["ok"]:
        raise RuntimeError(res["error"] or "Orchestrator 模型调用失败")
    parsed = _parse_json(res["text"])
    ctx["plan"] = parsed
    return {"output": parsed, "model_res": res}


async def _run_requirement(task: dict, node: dict, ctx: dict, snap: dict) -> dict[str, Any]:
    ag = snap.get("requirement") or {}
    sys_p = ag.get("system_prompt") or "Extract lighting requirements into strict JSON without fabricating missing fields."
    usr_p = (
        f"客户原始需求：\n{task['input_text']}\n默认客户名：{task.get('customer_name') or ''}\n"
        '请严格输出 JSON：\n'
        '{"customer_name":"","currency":"USD|CNY|EUR|","delivery_terms":"","target_price":"","language":"en|zh|vi|fr|ar",'
        '"items":[{"category":"","mounting":"recessed|track|surface|pendant|wall|","cutout_mm":null,"power_w":null,"cct":"","beam_angle":"","anti_glare":"","qty":null,"notes":""}],'
        '"missing_fields":[""],"need_clarification":false,"clarification_question":""}'
    )
    res = await invoke_model(
        "requirement", sys_p, usr_p,
        task_id=task["id"], node_id=node["id"], complexity=ag.get("complexity") or "high",
        modality=ag.get("modality") or "text", json_mode=True, snapshot=snap,
    )
    if not res["ok"]:
        raise RuntimeError(res["error"] or "Requirement 模型调用失败")
    parsed = _parse_json(res["text"])
    ctx["requirements"] = parsed
    return {"output": parsed, "model_res": res}


async def _run_stage_pending(task: dict, node: dict, ctx: dict, _snap: dict) -> dict[str, Any]:
    return {
        "output": {
            "stage_status": "awaiting_stage_integration",
            "agent_key": node["agent_key"],
            "message": f"节点「{node['agent_key']}」已在调度中心就位；真实广州资料/报价/邮件接口将在对应阶段（阶段2–8）接入，不返回虚假数据。",
            "received_context_keys": sorted(ctx.keys()),
        },
        "model_res": {"provider": "system", "model": "stage-gate", "latency_ms": 1, "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0},
    }


HANDLERS = {"orchestrator": _run_orchestrator, "requirement": _run_requirement, **SOURCING_HANDLERS, **QUOTE_HANDLERS, **EMAIL_HANDLERS, **FOLLOWUP_HANDLERS, **ORDER_HANDLERS}


def create_task(
    title: str, input_text: str, *, flow_key: str = "requirement_demo",
    trigger_type: str = "manual", customer_name: str = "", actor: str = "admin", start: bool = True,
) -> dict[str, Any]:
    flow = PRESET_FLOWS.get(flow_key) or PRESET_FLOWS["requirement_demo"]
    agents = {a["agent_key"]: {k: v for k, v in a.items() if k != "updated_at"} for a in list_agents()}
    task_uid = f"WF-{time.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
    ctx = {"flow_key": flow_key, "input_text": input_text.strip(), "customer_name": customer_name.strip()}
    clean_title = (title or input_text.strip()[:42] or "AI 选型与报价任务")[:120]
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO wf_tasks
               (task_uid, title, trigger_type, created_by, customer_name, status, current_step_no, input_text, context_json, config_snapshot_json)
               VALUES (%s,%s,%s,%s,%s,'queued',1,%s,%s::jsonb,%s::jsonb) RETURNING id""",
            (task_uid, clean_title, trigger_type, actor[:60], customer_name[:120], input_text,
             json.dumps(ctx, ensure_ascii=False), json.dumps(agents, ensure_ascii=False, default=str)),
        )
        task_id = int(cur.fetchone()["id"])
        for idx, akey in enumerate(flow["steps"], start=1):
            ag = agents.get(akey) or {"name": akey, "prompt_version": 1, "require_human_approval": False}
            idem = f"{task_uid}:s{idx}:{akey}"
            cur.execute(
                """INSERT INTO wf_task_nodes
                   (task_id, step_no, agent_key, label, status, require_approval, prompt_version, idempotency_key)
                   VALUES (%s,%s,%s,%s,'pending',%s,%s,%s)""",
                (task_id, idx, akey, ag.get("name") or akey, bool(ag.get("require_human_approval")), int(ag.get("prompt_version") or 1), idem),
            )
        conn.commit()
    if start:
        asyncio.create_task(execute_task(task_id))
    return get_task_detail(task_id) or {}


def _refresh_task_totals(cur: Any, task_id: int) -> None:
    cur.execute(
        """UPDATE wf_tasks SET
             total_tokens_in = COALESCE((SELECT SUM(tokens_in) FROM wf_task_nodes WHERE task_id=%s), 0),
             total_tokens_out = COALESCE((SELECT SUM(tokens_out + thoughts_tokens) FROM wf_task_nodes WHERE task_id=%s), 0),
             total_cost_usd = COALESCE((SELECT SUM(cost_usd) FROM wf_task_nodes WHERE task_id=%s), 0),
             updated_at = NOW()
           WHERE id = %s""",
        (task_id, task_id, task_id, task_id),
    )


async def execute_task(task_id: int, from_step: int | None = None) -> None:
    if task_id in _ACTIVE_TASKS:
        return
    _ACTIVE_TASKS.add(task_id)
    try:
        detail = get_task_detail(task_id)
        if not detail or detail["status"] in ("cancelled", "paused", "done"):
            return
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE wf_tasks SET status='running', error='', started_at=COALESCE(started_at, NOW()), updated_at=NOW() WHERE id=%s", (task_id,))
            conn.commit()
        ctx = dict(detail.get("context_json") or {})
        snap = dict(detail.get("config_snapshot_json") or {})
        for node in detail["nodes"]:
            step_no = int(node["step_no"])
            if from_step is not None and step_no < from_step:
                continue
            if node["status"] == "done":
                continue
            # Check live pause/cancel before running next node
            live = get_task_detail(task_id)
            if not live or live["status"] in ("paused", "cancelled"):
                return
            with pool.connection() as conn, conn.cursor() as cur:
                cur.execute(
                    """UPDATE wf_task_nodes SET status='running', attempt=attempt+1, input_json=%s::jsonb,
                              error='', started_at=NOW(), updated_at=NOW() WHERE id=%s""",
                    (json.dumps(ctx, ensure_ascii=False), node["id"]),
                )
                cur.execute("UPDATE wf_tasks SET current_step_no=%s, updated_at=NOW() WHERE id=%s", (step_no, task_id))
                conn.commit()
            await _pub_event(task_id, step_no, "running", f"Step {step_no}: {node['label']} 运行中")
            try:
                fn = HANDLERS.get(node["agent_key"], _run_stage_pending)
                res = await fn(live, node, ctx, snap)
                out, mr = res["output"], res["model_res"]
                need_wait = bool(node["require_approval"]) and not (node.get("approved_by") or "").strip()
                n_status = "waiting_approval" if need_wait else "done"
                with pool.connection() as conn, conn.cursor() as cur:
                    cur.execute(
                        """UPDATE wf_task_nodes
                           SET status=%s, provider=%s, model=%s, output_json=%s::jsonb,
                               latency_ms=%s, tokens_in=%s, tokens_out=%s, thoughts_tokens=%s, cost_usd=%s,
                               finished_at=NOW(), updated_at=NOW()
                           WHERE id=%s""",
                        (n_status, mr.get("provider", ""), mr.get("model", ""), json.dumps(out, ensure_ascii=False),
                         int(mr.get("latency_ms") or 0), int(mr.get("tokens_in") or 0), int(mr.get("tokens_out") or 0),
                         int(mr.get("thoughts_tokens") or 0), float(mr.get("cost_usd") or 0), node["id"]),
                    )
                    cur.execute("UPDATE wf_tasks SET context_json=%s::jsonb, updated_at=NOW() WHERE id=%s", (json.dumps(ctx, ensure_ascii=False), task_id))
                    _refresh_task_totals(cur, task_id)
                    conn.commit()
                if need_wait:
                    with pool.connection() as conn, conn.cursor() as cur:
                        cur.execute("UPDATE wf_tasks SET status='waiting_approval', updated_at=NOW() WHERE id=%s", (task_id,))
                        conn.commit()
                    await _pub_event(task_id, step_no, "waiting_approval", f"Step {step_no}: {node['label']} 等待人工确认")
                    return
                await _pub_event(task_id, step_no, "done", f"Step {step_no}: {node['label']} 完成")
            except Exception as exc:
                err = str(exc)[:240]
                with pool.connection() as conn, conn.cursor() as cur:
                    cur.execute("UPDATE wf_task_nodes SET status='failed', error=%s, finished_at=NOW(), updated_at=NOW() WHERE id=%s", (err, node["id"]))
                    cur.execute("UPDATE wf_tasks SET status='failed', error=%s, updated_at=NOW() WHERE id=%s", (err, task_id))
                    _refresh_task_totals(cur, task_id)
                    conn.commit()
                await _pub_event(task_id, step_no, "failed", f"Step {step_no}: {node['label']} 失败 - {err}")
                return
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE wf_tasks SET status='done', finished_at=NOW(), updated_at=NOW() WHERE id=%s", (task_id,))
            conn.commit()
        await _pub_event(task_id, 0, "done", "工作流执行完成")
    finally:
        _ACTIVE_TASKS.discard(task_id)


def pause_task(task_id: int, actor: str) -> dict[str, Any]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE wf_tasks SET status='paused', updated_at=NOW() WHERE id=%s AND status IN ('queued','running','waiting_approval')", (task_id,))
        conn.commit()
    return get_task_detail(task_id) or {}


def _check_retry_idempotent(cur: Any, task_id: int, keys: set[str]) -> None:
    if "delivery" in keys and cur.execute("SELECT 1 FROM wf_email_tasks WHERE task_id=%s AND status='sent' LIMIT 1", (task_id,)).fetchone():
        raise ValueError("幂等保护：该任务已存在成功发送的客户邮件，禁止重跑发信节点导致重复发信")
    if ({"quotation", "sync"} & keys) and cur.execute("SELECT 1 FROM wf_quotations WHERE task_id=%s AND status='approved' AND gz_sync_status='acked' LIMIT 1", (task_id,)).fetchone():
        raise ValueError("幂等保护：该任务已存在已批准并回传广州的正式报价，禁止重跑建单节点（如需改价请创建新版本）")


async def resume_task(task_id: int, actor: str) -> dict[str, Any]:
    if task_id in _ACTIVE_TASKS:
        return get_task_detail(task_id) or {}
    with pool.connection() as conn, conn.cursor() as cur:
        row = cur.execute("SELECT status FROM wf_tasks WHERE id=%s", (task_id,)).fetchone()
        if not row:
            raise ValueError("任务不存在")
        if row["status"] != "paused":
            raise ValueError("仅已暂停的任务支持恢复执行")
        next_step = int((cur.execute("SELECT COALESCE(MIN(step_no), 1) AS st FROM wf_task_nodes WHERE task_id=%s AND status<>'done'", (task_id,)).fetchone() or {}).get("st") or 1)
        cur.execute("UPDATE wf_tasks SET status='queued', updated_at=NOW() WHERE id=%s", (task_id,))
        conn.commit()
    await _pub_event(task_id, next_step, "queued", f"任务已由 {actor} 恢复执行")
    asyncio.create_task(execute_task(task_id, from_step=next_step))
    return get_task_detail(task_id) or {}


def cancel_task(task_id: int, actor: str) -> dict[str, Any]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE wf_tasks SET status='cancelled', updated_at=NOW() WHERE id=%s AND status <> 'done'", (task_id,))
        cur.execute("UPDATE wf_task_nodes SET status='cancelled', updated_at=NOW() WHERE task_id=%s AND status IN ('pending','waiting_approval','queued')", (task_id,))
        conn.commit()
    return get_task_detail(task_id) or {}


async def approve_node(task_id: int, step_no: int, actor: str, context_patch: dict[str, Any] | None = None) -> dict[str, Any]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT context_json FROM wf_tasks WHERE id=%s", (task_id,))
        row = cur.fetchone()
        if not row:
            raise ValueError("任务不存在")
        ctx = dict(row["context_json"] or {})
        if isinstance(context_patch, dict) and context_patch:
            ctx.update(context_patch)
        cur.execute(
            """UPDATE wf_task_nodes SET status='done', approved_by=%s, approved_at=NOW(), updated_at=NOW()
               WHERE task_id=%s AND step_no=%s RETURNING id""",
            (actor[:60], task_id, step_no),
        )
        if not cur.fetchone():
            raise ValueError("节点不存在")
        cur.execute("UPDATE wf_tasks SET status='queued', context_json=%s::jsonb, updated_at=NOW() WHERE id=%s",
                    (json.dumps(ctx, ensure_ascii=False), task_id))
        conn.commit()
    asyncio.create_task(execute_task(task_id, from_step=step_no + 1))
    return get_task_detail(task_id) or {}


async def retry_from_node(task_id: int, step_no: int, actor: str) -> dict[str, Any]:
    if task_id in _ACTIVE_TASKS:
        raise ValueError("任务正在运行中，请先暂停再重试")
    with pool.connection() as conn, conn.cursor() as cur:
        keys = {str(r["agent_key"]) for r in cur.execute("SELECT agent_key FROM wf_task_nodes WHERE task_id=%s AND step_no>=%s", (task_id, step_no)).fetchall()}
        if not keys:
            raise ValueError("目标节点不存在")
        _check_retry_idempotent(cur, task_id, keys)
        cur.execute("UPDATE wf_task_nodes SET status=CASE WHEN step_no=%s THEN 'retrying' ELSE 'pending' END, error='', approved_by='', approved_at=NULL, updated_at=NOW() WHERE task_id=%s AND step_no>=%s", (step_no, task_id, step_no))
        cur.execute("UPDATE wf_tasks SET status='queued', error='', updated_at=NOW() WHERE id=%s", (task_id,))
        conn.commit()
    await _pub_event(task_id, step_no, "retrying", f"Step {step_no} 已由 {actor} 触发重试")
    asyncio.create_task(execute_task(task_id, from_step=step_no))
    return get_task_detail(task_id) or {}
