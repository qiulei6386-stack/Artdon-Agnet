#!/usr/bin/env python3
"""Guangzhou mail bridge worker: syncs GZ mailboxes to Tokyo and sends due approved outreach via MailSmtp."""
from __future__ import annotations
import json
import os
import subprocess
import sys
import time
import urllib.request

TOKYO_API = os.environ.get("TOKYO_API_BASE", "https://raxlio.com/api/v1").rstrip("/")
SYNC_TOKEN = os.environ.get("ERP_SYNC_TOKEN", "")
PHP_MAIL = os.environ.get("GZ_MAIL_SEND_PHP", "/opt/artdon-ai-sync/gz_mail_send.php")
POLL_SEC = max(5, int(os.environ.get("MAIL_POLL_INTERVAL", "10")))


def api_call(path: str, method: str = "GET", payload: dict | None = None) -> dict:
    headers = {"X-Sync-Token": SYNC_TOKEN, "User-Agent": "ArtdonGzMailBridge/1.0"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(TOKYO_API + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_php(payload: dict) -> dict:
    proc = subprocess.run(
        ["php", PHP_MAIL],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=45,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        raise RuntimeError(err[:220])
    return json.loads(proc.stdout.strip().splitlines()[-1])


def sync_mailboxes() -> None:
    res = run_php({"mode": "list_accounts"})
    if res.get("ok") and res.get("accounts"):
        out = api_call("/erp/mailboxes-sync", "POST", {"accounts": res["accounts"]})
        print(f"[gz-mail] synced {out.get('synced', 0)} Guangzhou mailboxes", flush=True)


def poll_outbox() -> None:
    box = api_call("/erp/outreach-outbox")
    for item in box.get("pending") or []:
        tid = item["touch_id"]
        try:
            res = run_php({**item, "mode": "send"})
            api_call(f"/erp/outreach-outbox/{tid}/ack", "POST", res)
            print(f"[gz-mail] touch#{tid} ({item['from_email']} -> {item['to_email']}) ok={res.get('ok')}", flush=True)
        except Exception as exc:
            err = str(exc)[:220]
            try:
                api_call(f"/erp/outreach-outbox/{tid}/ack", "POST", {"ok": False, "error": err})
            except Exception:
                pass
            print(f"[gz-mail] touch#{tid} FAILED: {err}", file=sys.stderr, flush=True)


def main() -> None:
    if not SYNC_TOKEN:
        raise RuntimeError("ERP_SYNC_TOKEN is required")
    print(f"[gz-mail] bridge started -> {TOKYO_API} every {POLL_SEC}s", flush=True)
    tick = 0
    while True:
        try:
            if tick % 60 == 0:
                sync_mailboxes()
            poll_outbox()
        except Exception as exc:
            print(f"[gz-mail] loop error: {exc}", file=sys.stderr, flush=True)
        tick += 1
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
