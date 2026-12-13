"""Stage 8 Orchestrator node handler for Order Agent (Tokyo retention until GZ one-click import)."""
from __future__ import annotations

import time
from typing import Any

from .wf_order_handoff import create_or_get_order_handoff


async def run_order_node(task: dict[str, Any], _node: dict[str, Any], ctx: dict[str, Any], _snap: dict[str, Any]) -> dict[str, Any]:
    t0 = time.monotonic()
    actor = str(task.get("created_by") or "admin")
    qid = ctx.get("active_quote_id")
    if not qid:
        raise RuntimeError("未找到关联的已批准报价单，无法生成日本留存订单资料包")

    fid = (ctx.get("followup") or {}).get("followup_id")
    row = create_or_get_order_handoff(int(qid), actor, followup_id=int(fid) if fid else None, task_id=task["id"])
    ctx["order"] = {
        "handoff_id": row["id"],
        "handoff_uid": row["handoff_uid"],
        "status": row["status"],
        "po_number": row.get("po_number") or "",
        "policy": "retained_in_tokyo_until_order_confirmed_and_gz_import",
    }
    return {
        "output": ctx["order"],
        "model_res": {
            "provider": "system",
            "model": "order-retention-v1",
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "tokens_in": 0, "tokens_out": 0, "thoughts_tokens": 0, "cost_usd": 0.0,
        },
    }


ORDER_HANDLERS = {"order": run_order_node}
