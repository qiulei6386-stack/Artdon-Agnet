#!/usr/bin/env python3
"""Reset the LOCAL database to a production-like starting point (never point this at a real server).

  python3 dev/reset_local_db.py      # 需先停掉本地服务；DATABASE_URL 默认 127.0.0.1:55432
Creates the schema with the normal startup code, then adds what production already has: the 4 original UTC-hour
plans (seeded by startup), one old customer and two old-style runs without the new fields, plus a second local user
`sales2` / `local-sales2` (外贸业务) for checking that read state is per user, and `viewer2` / `local-viewer2` (只读访客).
"""
import json
import os
import sys

URL = os.environ.setdefault("DATABASE_URL", "postgresql://soulighting:soulighting@127.0.0.1:55432/soulighting")
os.environ.setdefault("ADMIN_PASSWORD", "local-admin")
here = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("PDF_DIR", os.path.join(here, ".data", "pdfs"))
sys.path.insert(0, os.path.join(here, "..", "backend"))
import psycopg  # noqa: E402

base, _, dbname = URL.rpartition("/")
with psycopg.connect(base + "/postgres", autocommit=True) as c:
    c.execute(f"DROP DATABASE IF EXISTS {dbname}")
    c.execute(f"CREATE DATABASE {dbname}")

from app.auth import hash_password  # noqa: E402
from app.db import init_db, pool  # noqa: E402

init_db()
with pool.connection() as conn:
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO crm_leads (name, country, domain, email, source, status)
                       VALUES ('Old Lead Lighting Co','Malaysia','oldlead.example','sales@oldlead.example','联网搜客(Gemini+官网核验)','pending_confirm') RETURNING id""")
        lid = cur.fetchone()["id"]
        cur.execute("""INSERT INTO lead_discovery_runs (campaign_id, country, city, keywords, status, found_raw, verified_sites, created_leads, skipped_duplicates,
                                                        details_json, started_at, finished_at)
                       VALUES (4,'Malaysia','Kuala Lumpur','commercial track lighting distributor supplier','done',5,4,1,0,%s::jsonb,
                               '2026-12-05 02:00:12+00','2026-12-05 02:03:40+00')""",
                    (json.dumps([{"name": "Old Lead Lighting Co", "domain": "oldlead.example", "status": "created", "lead_id": lid}]),))
        cur.execute("""INSERT INTO lead_discovery_runs (campaign_id, country, city, keywords, status, error, started_at, finished_at)
                       VALUES (1,'Vietnam','Ho Chi Minh City','commercial lighting distributor track spotlight','failed','Gemini 联网搜客调用失败：HTTP 429',
                               '2026-12-04 01:00:05+00','2026-12-04 01:00:09+00')""")
        cur.execute("INSERT INTO users (username, password_hash, role) VALUES ('sales2', %s, 'sales') ON CONFLICT (username) DO NOTHING", (hash_password("local-sales2"),))
        cur.execute("INSERT INTO users (username, password_hash, role) VALUES ('viewer2', %s, 'viewer') ON CONFLICT (username) DO NOTHING", (hash_password("local-viewer2"),))
    conn.commit()
pool.close()
print("local database reset:", URL.rpartition("@")[2])
