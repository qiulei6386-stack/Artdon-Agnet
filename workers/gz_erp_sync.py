#!/usr/bin/env python3
"""Read-only Guangzhou ERP sync agent -> pushes materials & reference FX rates to Tokyo."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import urllib.request

DEFAULT_REF_RATES = "/www/server/artdon_runtime/new_erp/reference_rates/latest.json"


def _post_json(url: str, token: str, payload: dict) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json", "X-Sync-Token": token},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_reference_rates(path: str) -> dict | None:
    p = Path(path)
    if not p.exists():
        return None
    raw = json.loads(p.read_text(encoding="utf-8"))
    return {"rates": raw.get("rates", {}), "as_of": raw.get("as_of"), "base": "EUR", "source": "gz_reference_rates"}


def load_mysql_materials_readonly() -> list[dict]:
    """Optional read-only MySQL pull if GZ_MYSQL_HOST/USER/PASSWORD/DB/QUERY env vars are provided."""
    host = os.environ.get("GZ_MYSQL_HOST")
    user = os.environ.get("GZ_MYSQL_USER")
    pw = os.environ.get("GZ_MYSQL_PASSWORD")
    db = os.environ.get("GZ_MYSQL_DB")
    sql = os.environ.get("GZ_MYSQL_MATERIAL_SQL")
    if not (host and user and pw and db and sql):
        return []
    import pymysql  # optional runtime dependency only when MySQL env is configured

    conn = pymysql.connect(host=host, user=user, password=pw, database=db, read_timeout=10, cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
        return [
            {
                "sku": str(r["sku"]),
                "name": str(r.get("name") or r["sku"]),
                "unit_cost_usd": float(r["unit_cost_usd"]) if r.get("unit_cost_usd") is not None else None,
                "stock_qty": int(r.get("stock_qty") or 0),
                "lead_days": int(r.get("lead_days") or 20),
                "source": "gz_erp_readonly",
            }
            for r in rows
        ]
    finally:
        conn.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="Guangzhou read-only ERP sync agent")
    ap.add_argument("--api-base", default=os.environ.get("TOKYO_API_BASE", "https://raxlio.com/api/v1"))
    ap.add_argument("--token", default=os.environ.get("ERP_SYNC_TOKEN", ""))
    ap.add_argument("--rates-file", default=os.environ.get("GZ_RATES_FILE", DEFAULT_REF_RATES))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    fx_payload = load_reference_rates(args.rates_file)
    mats = load_mysql_materials_readonly()
    if args.dry_run:
        print(json.dumps({"fx_payload": fx_payload, "materials_count": len(mats)}, ensure_ascii=False, indent=2))
        return
    if not args.token:
        raise SystemExit("ERP_SYNC_TOKEN is required when not using --dry-run")

    base = args.api_base.rstrip("/")
    if fx_payload and fx_payload["rates"]:
        print("FX sync:", _post_json(f"{base}/sync/erp/fx-rates", args.token, fx_payload))
    if mats:
        print("Materials sync:", _post_json(f"{base}/sync/erp/materials", args.token, {"items": mats}))


if __name__ == "__main__":
    main()
