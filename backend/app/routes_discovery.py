"""API routes for CSV import, product catalog sync, and >=85 auto-research settings."""
import csv
import io
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import require_perm, require_user, require_any_perm
from .catalog_sync import sync_artdon_catalog
from .country_scope import assert_country_allowed, user_countries
from .crawler import normalize_domain
from .db import pool
from .events import emit_event
from .gz_crm_index import match_gz_customer
from .lead_discovery import get_auto_research_config
from .scheduler import sweep_auto_research

router = APIRouter(prefix="/api/v1", tags=["lead-discovery"])


class CsvImportReq(BaseModel):
    csv_text: str
    source: str = "名单导入"


class DiscoverySettingsReq(BaseModel):
    auto_research_enabled: bool = True
    auto_research_min_score: int = 85


@router.post("/leads/import-csv")
async def import_csv_leads(req: CsvImportReq, user: dict = Depends(require_perm("can_run_discovery"))):
    text = req.csv_text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="CSV 内容为空")
    delim = "\t" if "\t" in text.splitlines()[0] else ","
    parsed_rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if user_countries(user):
        for idx, cols in enumerate(parsed_rows):
            if not cols or not any(c.strip() for c in cols):
                continue
            c0 = cols[0].strip().lower()
            if idx == 0 and c0 in ("name", "company", "公司名称", "客户名称"):
                continue
            assert_country_allowed(user, cols[1].strip() if len(cols) > 1 else "")
    created = skipped = gz_skipped = 0
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for idx, cols in enumerate(parsed_rows):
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
                if match_gz_customer(cur, domain=dom, name=name, emails=[eml] if eml else [], phones=[phone] if phone else []):
                    skipped += 1
                    gz_skipped += 1
                    continue
                prof = {"name": {"v": name, "c": "f"}, "site": {"v": dom, "c": "f" if dom else "u"}, "email": {"v": eml, "c": "f" if eml else "u"}, "phone": {"v": phone, "c": "f" if phone else "u"}}
                cur.execute(
                    """INSERT INTO crm_leads (name, country, domain, email, phone, contact, source, status, in_crm, profile_json)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,'pending_confirm',FALSE,%s::jsonb)""",
                    (name, country, dom, eml, phone, contact, req.source, json.dumps(prof, ensure_ascii=False)),
                )
                created += 1
        conn.commit()
    gz_note = f"（其中 {gz_skipped} 家为广州 CRM 已有）" if gz_skipped else ""
    await emit_event("lead", "import", "csv", "info", f"名单导入完成：新增待确认 {created} 条，去重跳过 {skipped} 条{gz_note}")
    return {"created": created, "skipped_duplicates": skipped, "gz_skipped": gz_skipped}


@router.post("/catalog/sync")
async def sync_catalog_endpoint(user: dict = Depends(require_perm("can_manage_llm"))):
    return await sync_artdon_catalog()


@router.get("/catalog/products")
def list_catalog_products(user: dict = Depends(require_any_perm("view_sourcing", "view_quotation", "view_discovery", "view_system", "can_manage_llm"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT slug, category, name, headline, summary, image_url, scene_image_url, specs_json, url, updated_at FROM product_catalog ORDER BY category, name")
            return cur.fetchall()


@router.get("/discovery/settings")
def get_discovery_settings(user: dict = Depends(require_any_perm("view_discovery", "can_run_discovery", "agent_discovery_plan"))):
    enabled, min_score = get_auto_research_config()
    return {"auto_research_enabled": enabled, "auto_research_min_score": min_score, "gz_crm_owner": str(user.get("display_name") or user.get("sub") or "")}


@router.put("/discovery/settings")
async def update_discovery_settings(req: DiscoverySettingsReq, user: dict = Depends(require_perm("agent_discovery_plan"))):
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
    try:
        from .rs_store import set_setting
        set_setting("threshold", min_score)
    except Exception:
        pass
    triggered = await sweep_auto_research() if req.auto_research_enabled else []
    return {"auto_research_enabled": req.auto_research_enabled, "auto_research_min_score": min_score, "gz_crm_owner": str(user.get("display_name") or user.get("sub") or ""), "triggered_ids": triggered}
