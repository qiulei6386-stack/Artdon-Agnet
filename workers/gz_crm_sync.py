"""Guangzhou production CRM outbox sync agent (pulls confirmed AI leads -> SUKIE CRM)."""
from __future__ import annotations
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

TOKYO_API = os.environ.get("TOKYO_API_BASE", "https://raxlio.com/api/v1").rstrip("/")
SYNC_TOKEN = os.environ.get("ERP_SYNC_TOKEN", "")
PHP_HELPER = os.environ.get("PHP_HELPER", "/opt/artdon-ai-sync/gz_crm_create.php")
POLL_SEC = max(3, int(os.environ.get("POLL_INTERVAL", "5")))


def api_call(path: str, method: str = "GET", payload: dict | None = None) -> dict:
    headers = {"X-Sync-Token": SYNC_TOKEN, "User-Agent": "ArtdonGzCrmSync/1.0"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(TOKYO_API + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def process_lead(lead: dict) -> dict:
    proc = subprocess.run(
        ["php", PHP_HELPER],
        input=json.dumps(lead, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=25,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        raise RuntimeError(err[:200])
    out = proc.stdout.strip().splitlines()[-1]
    return json.loads(out)


def run_once() -> int:
    res = api_call("/erp/crm-outbox")
    leads = res.get("leads") or []
    for lead in leads:
        lid = lead["id"]
        try:
            res_gz = process_lead(lead)
            api_call(f"/erp/crm-outbox/{lid}/ack", "POST", res_gz)
            print(f"[gz-crm-sync] lead#{lid} {lead.get('name')} -> {res_gz.get('status')} {res_gz.get('gz_customer_code')}", flush=True)
        except Exception as exc:
            err = str(exc)[:200]
            try:
                api_call(f"/erp/crm-outbox/{lid}/ack", "POST", {"status": "failed", "error": err, "gz_owner_name": "SUKIE"})
            except Exception:
                pass
            print(f"[gz-crm-sync] lead#{lid} FAILED: {err}", file=sys.stderr, flush=True)
    return len(leads)


def main() -> None:
    if not SYNC_TOKEN:
        raise RuntimeError("ERP_SYNC_TOKEN is required")
    print(f"[gz-crm-sync] polling {TOKYO_API}/erp/crm-outbox every {POLL_SEC}s", flush=True)
    while True:
        try:
            run_once()
        except Exception as exc:
            print(f"[gz-crm-sync] loop error: {exc}", file=sys.stderr, flush=True)
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
