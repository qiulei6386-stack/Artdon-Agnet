"""API routes for real-time B2B lead discovery, daily campaigns, and CSV import."""
import asyncio
import csv
import io
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import require_user
from .catalog_sync import sync_artdon_catalog
from .crawler import normalize_domain
from .db import pool
from .events import emit_event
from .lead_discovery import execute_discovery_run, get_auto_research_config
from .scheduler import sweep_auto_research

router = APIRouter(prefix="/api/v1", tags=["lead-discovery"])


class CampaignCreateReq(BaseModel):
    name: str
    country: str
    city: str = ""
    tz_offset: int = 7
    keywords: str
    max_results: int = 5
    enabled: bool = True
    schedule_hour_utc: int = 1


class CampaignPatchReq(BaseModel):
    enabled: bool | None = None
    keywords: str | None = None
    max_results: int | None = None
    schedule_hour_utc: int | None = None


class DiscoveryRunReq(BaseModel):
    campaign_id: int | None = None
    country: str = "Vietnam"
    city: str = "Ho Chi Minh City"
    tz_offset: int = 7
    keywords: str = "commercial lighting distributor track spotlight"
    max_results: int = 5


class CsvImportReq(BaseModel):
    csv_text: str
    source: str = "名单导入"


class DiscoverySettingsReq(BaseModel):
    auto_research_enabled: bool = True
    auto_research_min_score: int = 85


@router.get("/discovery/campaigns")
def list_campaigns(user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM lead_search_campaigns ORDER BY id ASC")
            return cur.fetchall()


@router.post("/discovery/campaigns")
def create_campaign(req: CampaignCreateReq, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO lead_search_campaigns
                   (name, country, city, tz_offset, keywords, max_results, enabled, schedule_hour_utc)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
                (req.name.strip(), req.country.strip(), req.city.strip(), req.tz_offset, req.keywords.strip(), max(1, min(15, req.max_results)), req.enabled, req.schedule_hour_utc % 24),
            )
            row = cur.fetchone()
        conn.commit()
    return row


@router.patch("/discovery/campaigns/{camp_id}")
def patch_campaign(camp_id: int, req: CampaignPatchReq, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM lead_search_campaigns WHERE id = %s", (camp_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Campaign not found")
            enabled = row["enabled"] if req.enabled is None else req.enabled
            keywords = row["keywords"] if req.keywords is None else req.keywords.strip()
            max_res = row["max_results"] if req.max_results is None else max(1, min(15, req.max_results))
            sched_hr = row["schedule_hour_utc"] if req.schedule_hour_utc is None else (req.schedule_hour_utc % 24)
            cur.execute(
                """UPDATE lead_search_campaigns SET enabled=%s, keywords=%s, max_results=%s, schedule_hour_utc=%s
                   WHERE id=%s RETURNING *""",
                (enabled, keywords, max_res, sched_hr, camp_id),
            )
            updated = cur.fetchone()
        conn.commit()
    return updated


@router.delete("/discovery/campaigns/{camp_id}")
def delete_campaign(camp_id: int, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM lead_search_campaigns WHERE id = %s RETURNING id", (camp_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Campaign not found")
        conn.commit()
    return {"ok": True}


@router.post("/discovery/run")
async def trigger_discovery(req: DiscoveryRunReq, user: dict = Depends(require_user)):
    country, city, tz, kw, max_res, camp_id = req.country.strip(), req.city.strip(), req.tz_offset, req.keywords.strip(), max(1, min(10, req.max_results)), req.campaign_id
    if camp_id is not None:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM lead_search_campaigns WHERE id = %s", (camp_id,))
                camp = cur.fetchone()
                if not camp:
                    raise HTTPException(status_code=404, detail="Campaign not found")
                country, city, tz, kw, max_res = camp["country"], camp["city"], int(camp["tz_offset"]), camp["keywords"], int(camp["max_results"])
    if not country or not kw:
        raise HTTPException(status_code=400, detail="国家和关键词不能为空")

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO lead_discovery_runs (campaign_id, country, city, keywords, status)
                   VALUES (%s, %s, %s, %s, 'running') RETURNING id""",
                (camp_id, country, city, kw),
            )
            run_id = cur.fetchone()["id"]
        conn.commit()

    asyncio.create_task(execute_discovery_run(run_id, country, city, tz, kw, max_res, camp_id))
    return {"run_id": run_id, "status": "running"}


@router.get("/discovery/runs")
def list_runs(user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM lead_discovery_runs ORDER BY id DESC LIMIT 30")
            return cur.fetchall()


@router.get("/discovery/runs/{run_id}")
def get_run(run_id: int, user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM lead_discovery_runs WHERE id = %s", (run_id,))
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Discovery run not found")
    return row


@router.post("/leads/import-csv")
async def import_csv_leads(req: CsvImportReq, user: dict = Depends(require_user)):
    text = req.csv_text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="CSV 内容为空")
    delim = "\t" if "\t" in text.splitlines()[0] else ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    created = skipped = 0
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for idx, cols in enumerate(reader):
                if not cols or not any(c.strip() for c in cols):
                    continue
                cols = [c.strip() for c in cols]
                if idx == 0 and cols[0].lower() in ("name", "company", "公司名称", "客户名称"):
                    continue
                name = cols[0]
                country = cols[1] if len(cols) > 1 else ""
                dom = normalize_domain(cols[2]) if len(cols) > 2 else ""
                eml = cols[3].lower() if len(cols) > 3 else ""
                phone = cols[4] if len(cols) > 4 else ""
                contact = cols[5] if len(cols) > 5 else ""
                if not dom and "@" in eml:
                    dom = normalize_domain(eml.split("@", 1)[1])
                ph_digits = "".join(c for c in phone if c.isdigit())
                cur.execute(
                    """SELECT id FROM crm_leads
                       WHERE (domain <> '' AND lower(domain) = %s)
                          OR (email <> '' AND lower(email) = %s AND %s <> '')
                          OR (phone <> '' AND regexp_replace(phone, '\\D', '', 'g') = %s AND %s <> '')
                       LIMIT 1""",
                    (dom, eml, eml, ph_digits, ph_digits),
                )
                if cur.fetchone():
                    skipped += 1
                    continue
                prof = {"name": {"v": name, "c": "f"}, "site": {"v": dom, "c": "f" if dom else "u"}, "email": {"v": eml, "c": "f" if eml else "u"}, "phone": {"v": phone, "c": "f" if phone else "u"}}
                cur.execute(
                    """INSERT INTO crm_leads (name, country, domain, email, phone, contact, source, status, in_crm, profile_json)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,'pending_confirm',FALSE,%s::jsonb)""",
                    (name, country, dom, eml, phone, contact, req.source, json.dumps(prof, ensure_ascii=False)),
                )
                created += 1
        conn.commit()
    await emit_event("lead", "import", "csv", "info", f"名单导入完成：新增待确认 {created} 条，去重跳过 {skipped} 条")
    return {"created": created, "skipped_duplicates": skipped}


@router.post("/catalog/sync")
async def sync_catalog_endpoint(user: dict = Depends(require_user)):
    return await sync_artdon_catalog()


@router.get("/catalog/products")
def list_catalog_products(user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT slug, category, name, headline, summary, url, updated_at FROM product_catalog ORDER BY category, name")
            return cur.fetchall()


@router.get("/discovery/settings")
def get_discovery_settings(user: dict = Depends(require_user)):
    enabled, min_score = get_auto_research_config()
    return {"auto_research_enabled": enabled, "auto_research_min_score": min_score, "gz_crm_owner": "SUKIE"}


@router.put("/discovery/settings")
async def update_discovery_settings(req: DiscoverySettingsReq, user: dict = Depends(require_user)):
    min_score = max(0, min(100, int(req.auto_research_min_score)))
    st = "enabled" if req.auto_research_enabled else "disabled"
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO system_configs (sys_key, display_name, description, endpoint_url, status, updated_at)
                   VALUES ('auto_research_min_score', '自动背调触发分数线', '初筛评分≥该分值自动触发深度背调', %s, %s, NOW())
                   ON CONFLICT (sys_key) DO UPDATE SET endpoint_url = EXCLUDED.endpoint_url, status = EXCLUDED.status, updated_at = NOW()""",
                (str(min_score), st),
            )
        conn.commit()
    triggered = await sweep_auto_research() if req.auto_research_enabled else []
    return {"auto_research_enabled": req.auto_research_enabled, "auto_research_min_score": min_score, "gz_crm_owner": "SUKIE", "triggered_ids": triggered}
