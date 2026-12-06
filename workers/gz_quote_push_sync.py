#!/usr/bin/env python3
"""Guangzhou quotation bridge worker (pushes confirmed AI quotes to GZ ERP drafts & polls approvals)."""
from __future__ import annotations
import json
import os
import subprocess
import sys
import time
import urllib.request

TOKYO_API = os.environ.get("TOKYO_API_BASE", "https://raxlio.com/api/v1").rstrip("/")
SYNC_TOKEN = os.environ.get("ERP_SYNC_TOKEN", "")
PHP_HELPER = os.environ.get("GZ_QUOTE_IMPORT_PHP", "/opt/artdon-ai-sync/gz_quote_import.php")
POLL_SEC = max(4, int(os.environ.get("QUOTE_POLL_INTERVAL", "5")))


def api_call(path: str, method: str = "GET", payload: dict | None = None) -> dict:
    headers = {"X-Sync-Token": SYNC_TOKEN, "User-Agent": "ArtdonGzQuotePush/1.0"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(TOKYO_API + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_php(payload: dict) -> dict:
    proc = subprocess.run(
        ["php", PHP_HELPER],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=30,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        raise RuntimeError(err[:220])
    out = proc.stdout.strip().splitlines()[-1]
    return json.loads(out)


def sync_once(do_poll: bool) -> None:
    box = api_call("/erp/gz-quote-outbox")
    for q in box.get("pending") or []:
        qid = q["id"]
        target = "submit" if q.get("gz_sync_status") == "queued_submit" else "draft"
        try:
            res = run_php({**q, "mode": "push", "target_action": target})
            api_call(f"/erp/gz-quote-outbox/{qid}/ack", "POST", res)
            print(
                f"[gz-quote-push] quote#{qid} ({q.get('qid')}) -> {res.get('status')} {res.get('gz_quote_number')} [{res.get('gz_status')}]",
                flush=True,
            )
        except Exception as exc:
            err = str(exc)[:220]
            try:
                api_call(f"/erp/gz-quote-outbox/{qid}/ack", "POST", {"status": "failed", "error": err})
            except Exception:
                pass
            print(f"[gz-quote-push] quote#{qid} FAILED: {err}", file=sys.stderr, flush=True)

    poll_ids = box.get("poll_ids") or []
    if do_poll and poll_ids:
        try:
            res = run_php({"mode": "poll", "ids": poll_ids})
            if res.get("ok") and res.get("records"):
                api_call("/erp/gz-quote-status-sync", "POST", {"records": res["records"]})
        except Exception as exc:
            print(f"[gz-quote-push] poll error: {exc}", file=sys.stderr, flush=True)


def main() -> None:
    if not SYNC_TOKEN:
        raise RuntimeError("ERP_SYNC_TOKEN is required")
    print(f"[gz-quote-push] polling {TOKYO_API}/erp/gz-quote-outbox every {POLL_SEC}s", flush=True)
    tick = 0
    while True:
        try:
            sync_once(do_poll=(tick % 3 == 0))
        except Exception as exc:
            print(f"[gz-quote-push] loop error: {exc}", file=sys.stderr, flush=True)
        tick += 1
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
