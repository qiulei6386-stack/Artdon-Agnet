#!/usr/bin/env python3
"""Read-only Guangzhou quote catalog sync worker (BOMs + Yifei materials + FX + policy -> Tokyo)."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request

TOKYO_API = os.environ.get("TOKYO_API_BASE", "https://raxlio.com/api/v1").rstrip("/")
SYNC_TOKEN = os.environ.get("ERP_SYNC_TOKEN", "")
PHP_HELPER = str(Path(__file__).with_name("gz_quote_export.php"))


def post_chunk(token: str, payload: dict) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{TOKYO_API}/erp/quote-catalog-sync",
        data=data,
        method="POST",
        headers={"Content-Type": "application/json", "X-Sync-Token": token, "User-Agent": "ArtdonGzQuoteSync/1.0"},
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    proc = subprocess.run(["php", PHP_HELPER], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        print(f"gz_quote_export.php failed: {proc.stderr}", file=sys.stderr)
        return 1
    data = json.loads(proc.stdout)
    boms = data.get("boms") or []
    comps = data.get("components") or []
    custs = data.get("customers") or []
    print(
        f"Exported: boms={len(boms)}, components={len(comps)}, customers={len(custs)}, std_configs={len(data.get('std_configs') or [])}, fx={data.get('fx')}"
    )
    if args.dry_run:
        return 0
    if not SYNC_TOKEN:
        print("Missing ERP_SYNC_TOKEN", file=sys.stderr)
        return 2

    res_meta = post_chunk(SYNC_TOKEN, {
        "fx": data.get("fx"),
        "policy": data.get("policy"),
        "std_configs": data.get("std_configs") or [],
        "doc_profiles": data.get("doc_profiles") or {},
    })
    print("Synced meta:", res_meta)

    for i in range(0, len(boms), 50):
        res_b = post_chunk(SYNC_TOKEN, {"boms": boms[i:i + 50]})
        print(f"Synced boms {i}-{i + len(boms[i:i + 50])}:", res_b)

    for i in range(0, len(comps), 300):
        res_c = post_chunk(SYNC_TOKEN, {"components": comps[i:i + 300]})
        print(f"Synced components {i}-{i + len(comps[i:i + 300])}:", res_c)

    for i in range(0, len(custs), 300):
        res_u = post_chunk(SYNC_TOKEN, {"customers": custs[i:i + 300]})
        print(f"Synced customers {i}-{i + len(custs[i:i + 300])}:", res_u)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
