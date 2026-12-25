"""Guangzhou production CRM outbox sync agent (pulls confirmed AI leads + dossiers -> SUKIE CRM)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request

from gz_research_media import download_lead_research_media
from gz_research_requests import process_research_requests

TOKYO_API = os.environ.get("TOKYO_API_BASE", "https://raxlio.com/api/v1").rstrip("/")
SYNC_TOKEN = os.environ.get("ERP_SYNC_TOKEN", "")
PHP_HELPER = os.environ.get("PHP_HELPER", "/opt/artdon-ai-sync/gz_crm_create.php")
PHP_EXPORT_HELPER = os.environ.get("PHP_EXPORT_HELPER", "/opt/artdon-ai-sync/gz_crm_export.php")
POLL_SEC = max(3, int(os.environ.get("POLL_INTERVAL", "5")))
INDEX_SYNC_SEC = max(60, int(os.environ.get("INDEX_SYNC_INTERVAL", "600")))


def api_call(path: str, method: str = "GET", payload: dict | None = None, timeout: int = 30) -> dict:
    headers = {"X-Sync-Token": SYNC_TOKEN, "User-Agent": "ArtdonGzCrmSync/1.0"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(TOKYO_API + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def sync_customer_index() -> None:
    proc = subprocess.run(["php", PHP_EXPORT_HELPER], text=True, capture_output=True, timeout=35)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        raise RuntimeError(err[:200])
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    customers = payload.get("customers") or []
    all_ids = [int(c["gz_id"]) for c in customers if int(c.get("gz_id") or 0) > 0]
    if not customers:
        return
    res = {}
    batch_size = 800
    for start in range(0, len(customers), batch_size):
        chunk = customers[start:start + batch_size]
        is_last = (start + batch_size) >= len(customers)
        body = {"customers": chunk, "prune": is_last, "active_ids": all_ids if is_last else None}
        res = api_call("/erp/customers-index", "POST", body, timeout=45)
    print(
        f"[gz-crm-sync] customer-index synced: total={res.get('synced', 0)} with_domain={res.get('with_domain', 0)} matched_leads={res.get('matched_leads', 0)}",
        flush=True,
    )


def process_lead(lead: dict) -> dict:
    enriched = dict(lead)
    if enriched.get("research_json") or enriched.get("has_pdf") or enriched.get("research_media"):
        enriched["local_research_files"] = download_lead_research_media(TOKYO_API, SYNC_TOKEN, enriched)
    proc = subprocess.run(
        ["php", PHP_HELPER],
        input=json.dumps(enriched, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=45,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        raise RuntimeError(err[:220])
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
            rstat = res_gz.get("research") or {}
            print(
                f"[gz-crm-sync] lead#{lid} {lead.get('name')} -> {res_gz.get('status')} {res_gz.get('gz_customer_code')} (pdf={rstat.get('pdf')} imgs={rstat.get('images')})",
                flush=True,
            )
        except Exception as exc:
            err = str(exc)[:200]
            try:
                api_call(f"/erp/crm-outbox/{lid}/ack", "POST", {"status": "failed", "error": err, "gz_owner_name": "SUKIE"})
            except Exception:
                pass
            print(f"[gz-crm-sync] lead#{lid} FAILED: {err}", file=sys.stderr, flush=True)
    return len(leads)


def run_backfill() -> None:
    after_id = 0
    stats = {"processed": 0, "dossier_saved": 0, "pdfs": 0, "images": 0, "errors": 0}
    while True:
        res = api_call(f"/erp/research-backfill?after_id={after_id}&limit=25", timeout=45)
        leads = res.get("leads") or []
        if not leads:
            break
        for lead in leads:
            lid = int(lead["id"])
            after_id = max(after_id, lid)
            stats["processed"] += 1
            try:
                res_gz = process_lead(lead)
                rstat = res_gz.get("research") or {}
                if rstat.get("dossier_saved"):
                    stats["dossier_saved"] += 1
                if rstat.get("pdf"):
                    stats["pdfs"] += 1
                stats["images"] += int(rstat.get("images") or 0)
                print(
                    f"[backfill] lead#{lid} -> {res_gz.get('gz_customer_code')} pdf={rstat.get('pdf')} imgs={rstat.get('images')}",
                    flush=True,
                )
            except Exception as exc:
                stats["errors"] += 1
                print(f"[backfill] lead#{lid} FAILED: {str(exc)[:180]}", file=sys.stderr, flush=True)
    print(f"[backfill] DONE {json.dumps(stats, ensure_ascii=False)}", flush=True)


def main() -> None:
    if not SYNC_TOKEN:
        raise RuntimeError("ERP_SYNC_TOKEN is required")
    if "--backfill" in sys.argv:
        run_backfill()
        return
    print(f"[gz-crm-sync] polling {TOKYO_API}/erp/crm-outbox every {POLL_SEC}s; index sync every {INDEX_SYNC_SEC}s", flush=True)
    last_index_sync = 0.0
    while True:
        now = time.monotonic()
        if now - last_index_sync >= INDEX_SYNC_SEC or last_index_sync == 0.0:
            try:
                sync_customer_index()
                last_index_sync = now
            except Exception as exc:
                last_index_sync = now - INDEX_SYNC_SEC + 60.0
                print(f"[gz-crm-sync] customer-index error: {exc}", file=sys.stderr, flush=True)
        try:
            process_research_requests(api_call)
        except Exception as exc:
            print(f"[gz-crm-sync] research-req error: {exc}", file=sys.stderr, flush=True)
        try:
            run_once()
        except Exception as exc:
            print(f"[gz-crm-sync] loop error: {exc}", file=sys.stderr, flush=True)
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
