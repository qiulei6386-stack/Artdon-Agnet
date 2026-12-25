"""Dispatch CRM-initiated research requests to Tokyo Agent and relay live progress."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error

PHP_REQ_HELPER = os.environ.get("PHP_REQ_HELPER", "/opt/artdon-ai-sync/gz_research_requests.php")


def _run_php_list() -> dict:
    proc = subprocess.run(["php", PHP_REQ_HELPER, "list"], text=True, capture_output=True, timeout=20)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        raise RuntimeError(err[:200])
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _run_php_update(payload: dict) -> dict:
    proc = subprocess.run(
        ["php", PHP_REQ_HELPER, "update"],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=20,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        raise RuntimeError(err[:200])
    return json.loads(proc.stdout.strip().splitlines()[-1])


def process_research_requests(api_call) -> None:
    """Poll queued/running customer_research_requests and bridge them with Tokyo Agent."""
    data = _run_php_list()
    if not data.get("ready"):
        return

    for req in data.get("queued") or []:
        rid = int(req["id"])
        body = dict(req.get("payload") or {})
        body["gz_request_id"] = str(req.get("public_id") or "")
        if req.get("note"):
            body["note"] = str(req["note"])
        try:
            res = api_call("/erp/research-requests", "POST", body, timeout=25)
            lid = int(res.get("lead_id") or 0)
            _run_php_update({
                "id": rid,
                "status": "running",
                "tokyo_lead_id": lid or None,
                "progress_json": {
                    "step": 1,
                    "total_steps": 6,
                    "stage_short": "已派发日本",
                    "stage": "日本 AI Agent 已接单，正在启动背调…",
                    "pct": 8,
                },
            })
            print(f"[gz-research-req] req#{rid} {body.get('name')} -> lead#{lid} dispatched", flush=True)
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:200]
            if 400 <= exc.code < 500:
                _run_php_update({"id": rid, "status": "failed", "error_message": f"派发被拒绝({exc.code}): {err_body}"})
            print(f"[gz-research-req] req#{rid} HTTP {exc.code}: {err_body}", file=sys.stderr, flush=True)
        except Exception as exc:
            print(f"[gz-research-req] req#{rid} dispatch error: {str(exc)[:180]}", file=sys.stderr, flush=True)

    for req in data.get("running") or []:
        rid = int(req["id"])
        lid = int(req.get("tokyo_lead_id") or 0)
        if lid <= 0:
            continue
        try:
            st = api_call(f"/erp/research-requests/{lid}/status", "GET", timeout=15)
            live = st.get("live")
            r_status = str(st.get("research_status") or "")
            gz_status = str(st.get("gz_sync_status") or "")
            if isinstance(live, dict):
                _run_php_update({
                    "id": rid,
                    "status": "running",
                    "tokyo_lead_id": lid,
                    "progress_json": {
                        "step": int(live.get("step") or 1),
                        "total_steps": int(live.get("total_steps") or 6),
                        "stage_short": str(live.get("stage_short") or "背调中")[:20],
                        "stage": str(live.get("stage") or "正在执行背调…")[:120],
                        "pct": int(live.get("pct") or 10),
                    },
                })
            elif r_status == "failed":
                err = str(st.get("error") or "日本 AI Agent 背调失败")[:400]
                _run_php_update({"id": rid, "status": "failed", "tokyo_lead_id": lid, "error_message": err})
                print(f"[gz-research-req] req#{rid} lead#{lid} FAILED: {err[:120]}", flush=True)
            elif r_status == "done" and gz_status == "pending":
                _run_php_update({
                    "id": rid,
                    "status": "running",
                    "tokyo_lead_id": lid,
                    "progress_json": {
                        "step": 6,
                        "total_steps": 6,
                        "stage_short": "回传广州",
                        "stage": "背调完成，正在回传 A4 PDF 与图片至广州 CRM…",
                        "pct": 96,
                    },
                })
            elif r_status == "done" and gz_status in ("synced", "linked_existing"):
                _run_php_update({
                    "id": rid,
                    "status": "done",
                    "tokyo_lead_id": lid,
                    "complete_if_synced": True,
                    "progress_json": {
                        "step": 6,
                        "total_steps": 6,
                        "stage_short": "已完成",
                        "stage": "背调报告、PDF 与图片已同步入库",
                        "pct": 100,
                    },
                })
        except Exception as exc:
            print(f"[gz-research-req] req#{rid} poll error: {str(exc)[:140]}", file=sys.stderr, flush=True)
