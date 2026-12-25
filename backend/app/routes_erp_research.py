"""Sync-token-protected deep-research PDF, photo, backfill, and CRM-trigger endpoints."""
import asyncio
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .auth import require_sync_token
from .config import settings
from .db import pool
from .dossier_pdf import generate_lead_dossier_pdf
from .events import emit_event
from .lead_research import run_deep_research
from .research_live import list_live

router = APIRouter(prefix="/api/v1", tags=["erp-research-sync"])

_IMG_RE = re.compile(r"(?:[cpg]|sv|gp|gm)\d{1,3}\.jpg")
_KIND_ORDER = {"streetview": 0, "place": 1, "case": 2, "product": 3, "gallery": 4, "other": 5}
_FREE_MAIL_HOSTS = {
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com",
    "icloud.com", "qq.com", "163.com", "126.com", "foxmail.com", "protonmail.com",
}
_URL_RE = re.compile(r"(?:https?://|www\.)[A-Za-z0-9.-]+\.[A-Za-z]{2,}", re.I)


def _fallback_kind(filename: str) -> str:
    if filename.startswith(("sv", "gm")):
        return "streetview"
    if filename.startswith("gp"):
        return "place"
    if filename.startswith("c"):
        return "case"
    if filename.startswith("p"):
        return "product"
    if filename.startswith("g"):
        return "gallery"
    return "other"


def _build_media_meta(research_json: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    rj = research_json if isinstance(research_json, dict) else {}
    info: dict[str, dict[str, Any]] = {}
    sv = rj.get("streetview") if isinstance(rj.get("streetview"), dict) else {}
    for ph in sv.get("photos") or []:
        if isinstance(ph, dict) and ph.get("file"):
            fn = str(ph["file"]).strip()
            kind = "streetview" if ph.get("kind") == "streetview" else "place"
            info[fn] = {
                "file_kind": kind,
                "caption": str(ph.get("label") or "")[:240],
                "meta": {"date": str(ph.get("date") or "")[:40]},
            }
    for it in rj.get("project_cases") or []:
        if isinstance(it, dict) and it.get("image"):
            fn = str(it["image"]).strip()
            info[fn] = {
                "file_kind": "case",
                "caption": str(it.get("name") or "")[:240],
                "meta": {
                    "sector": str(it.get("sector") or "")[:80],
                    "details": str(it.get("details") or "")[:220],
                    "url": str(it.get("url") or "")[:280],
                },
            }
    for it in rj.get("website_products") or []:
        if isinstance(it, dict) and it.get("image"):
            fn = str(it["image"]).strip()
            info[fn] = {
                "file_kind": "product",
                "caption": str(it.get("name") or "")[:240],
                "meta": {
                    "category": str(it.get("category") or "")[:80],
                    "highlights": str(it.get("highlights") or "")[:220],
                    "url": str(it.get("url") or "")[:280],
                },
            }
    for it in rj.get("gallery") or []:
        if isinstance(it, dict) and it.get("file"):
            fn = str(it["file"]).strip()
            if fn in info:
                continue
            info[fn] = {
                "file_kind": "gallery",
                "caption": str(it.get("caption") or "")[:240],
                "meta": {
                    "page": str(it.get("page") or "")[:280],
                    "subkind": str(it.get("kind") or "")[:40],
                },
            }
    return info


def list_lead_research_media(lead_id: int, research_json: dict[str, Any] | None) -> list[dict[str, Any]]:
    img_dir = Path(settings.pdf_dir) / "dossier_img" / f"lead_{lead_id}"
    if not img_dir.is_dir():
        return []
    meta_map = _build_media_meta(research_json)
    items: list[dict[str, Any]] = []
    for p in img_dir.iterdir():
        if not p.is_file() or p.is_symlink() or not _IMG_RE.fullmatch(p.name):
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if size <= 0 or size > 8 * 1024 * 1024:
            continue
        rec = meta_map.get(p.name) or {}
        kind = str(rec.get("file_kind") or _fallback_kind(p.name))
        items.append({
            "source_name": p.name,
            "file_kind": kind,
            "caption": str(rec.get("caption") or "")[:240],
            "meta": rec.get("meta") if isinstance(rec.get("meta"), dict) else {},
            "byte_size": size,
        })
    items.sort(key=lambda x: (_KIND_ORDER.get(x["file_kind"], 9), x["source_name"]))
    for idx, it in enumerate(items):
        it["sort_order"] = idx
    return items


def enrich_outbox_lead(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    lid = int(out["id"])
    rj = out.get("research_json") if isinstance(out.get("research_json"), dict) else {}
    pdf_path = str(out.pop("dossier_pdf_path", "") or "")
    has_pdf = bool(pdf_path and Path(pdf_path).is_file()) or bool(rj.get("executive_summary"))
    ra = out.get("researched_at")
    if isinstance(ra, datetime):
        out["researched_at"] = ra.isoformat()
    out["has_pdf"] = has_pdf
    out["research_media"] = list_lead_research_media(lid, rj)
    return out


@router.get("/erp/leads/{lead_id}/dossier.pdf")
def sync_lead_dossier_pdf(lead_id: int, _tok: str = Depends(require_sync_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    pdf_path = str(lead.get("dossier_pdf_path") or "")
    if not pdf_path or not Path(pdf_path).is_file():
        rj = lead.get("research_json") or {}
        if not isinstance(rj, dict) or not rj.get("executive_summary"):
            raise HTTPException(status_code=404, detail="Dossier PDF not available")
        pdf_path = generate_lead_dossier_pdf(lead, rj)
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE crm_leads SET dossier_pdf_path = %s WHERE id = %s", (pdf_path, lead_id))
            conn.commit()
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="artdon_dossier_lead_{lead_id}.pdf"', "Cache-Control": "no-store"},
    )


@router.get("/erp/leads/{lead_id}/research-image/{name}")
def sync_lead_research_image(lead_id: int, name: str, _tok: str = Depends(require_sync_token)):
    if not _IMG_RE.fullmatch(name):
        raise HTTPException(status_code=404, detail="Image not found")
    path = Path(settings.pdf_dir) / "dossier_img" / f"lead_{lead_id}" / name
    if not path.is_file() or path.is_symlink():
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/erp/research-backfill")
def list_research_backfill(
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=30, ge=1, le=50),
    _tok: str = Depends(require_sync_token),
):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, name, country, city, domain, email, phone, contact, ai_note,
                          review_note, customer_level, profile_json, research_json,
                          gz_owner_name, gz_customer_uuid, gz_customer_code,
                          research_status, dossier_pdf_path, researched_at
                   FROM crm_leads
                   WHERE gz_sync_status IN ('synced', 'linked_existing')
                     AND research_status = 'done'
                     AND status <> 'dropped'
                     AND id > %s
                   ORDER BY id ASC LIMIT %s""",
                (after_id, limit),
            )
            rows = [enrich_outbox_lead(r) for r in cur.fetchall()]
    return {"leads": rows}


class CrmResearchReq(BaseModel):
    gz_request_id: str = ""
    gz_customer_uuid: str = ""
    gz_customer_code: str = ""
    name: str
    name_en: str = ""
    country: str = ""
    city: str = ""
    domain: str = ""
    email: str = ""
    phone: str = ""
    contact: str = ""
    address: str = ""
    owner_name: str = "SUKIE"
    note: str = ""


def _clean_host(raw: str) -> str:
    s = re.sub(r"^https?://", "", (raw or "").strip().lower()).split("/", 1)[0].split("?", 1)[0].split(":", 1)[0].strip(".")
    s = s[4:] if s.startswith("www.") else s
    return s if ("." in s and " " not in s) else ""


def _derive_domain(domain: str, email: str, note: str) -> str:
    dom = _clean_host(domain)
    if dom:
        return dom
    m = _URL_RE.search(note or "")
    if m and (dom := _clean_host(m.group(0))):
        return dom
    eh = _clean_host(email.split("@", 1)[1]) if "@" in (email or "") else ""
    return eh if (eh and eh not in _FREE_MAIL_HOSTS) else ""


@router.post("/erp/research-requests")
async def trigger_crm_research(req: CrmResearchReq, _tok: str = Depends(require_sync_token)):
    name = (req.name or req.name_en or "").strip()[:160]
    if not name:
        raise HTTPException(status_code=400, detail="客户名称不能为空")
    gz_uuid, gz_code = req.gz_customer_uuid.strip()[:60], req.gz_customer_code.strip()[:40]
    country, city = (req.country or "").strip()[:60] or "未知", (req.city or "").strip()[:60]
    email, phone = (req.email or "").strip().lower()[:160], (req.phone or "").strip()[:80]
    contact, address = (req.contact or "").strip()[:100], (req.address or "").strip()[:260]
    owner_name, note = (req.owner_name or "SUKIE").strip()[:60] or "SUKIE", (req.note or "").strip()[:500]
    dom, live_map, created = _derive_domain(req.domain, email, note), list_live(), False
    with pool.connection() as conn:
        with conn.cursor() as cur:
            row = None
            for sql, arg in [
                ("SELECT * FROM crm_leads WHERE gz_customer_uuid = %s ORDER BY id DESC LIMIT 1", gz_uuid),
                ("SELECT * FROM crm_leads WHERE gz_customer_code = %s ORDER BY id DESC LIMIT 1", gz_code),
                ("SELECT * FROM crm_leads WHERE domain <> '' AND lower(domain) = %s ORDER BY id DESC LIMIT 1", dom),
                ("SELECT * FROM crm_leads WHERE lower(name) = lower(%s) ORDER BY id DESC LIMIT 1", name),
            ]:
                if not row and arg:
                    cur.execute(sql, (arg,))
                    row = cur.fetchone()
            if row:
                lid = int(row["id"])
                if str(lid) in live_map:
                    return {"lead_id": lid, "research_status": "running", "already_running": True, "created_lead": False}
                prof = dict(row.get("profile_json") or {})
                for k, v in [("address", address), ("site", dom), ("email", email), ("phone", phone), ("contact", contact)]:
                    if v:
                        prof[k] = {"v": v, "c": "f"}
                cur.execute(
                    """UPDATE crm_leads
                       SET domain = COALESCE(NULLIF(%s,''), domain), email = COALESCE(NULLIF(%s,''), email),
                           phone = COALESCE(NULLIF(%s,''), phone), contact = COALESCE(NULLIF(%s,''), contact),
                           country = CASE WHEN country IN ('','未知') AND %s <> '未知' THEN %s ELSE country END,
                           city = COALESCE(NULLIF(%s,''), city),
                           gz_customer_uuid = COALESCE(NULLIF(%s,''), gz_customer_uuid),
                           gz_customer_code = COALESCE(NULLIF(%s,''), gz_customer_code),
                           gz_owner_name = COALESCE(NULLIF(%s,''), gz_owner_name),
                           review_note = CASE WHEN %s <> '' THEN %s ELSE review_note END,
                           in_crm = TRUE, status = 'confirmed', gz_sync_status = 'synced', gz_sync_error = '',
                           profile_json = %s::jsonb, research_status = 'running', updated_at = NOW()
                       WHERE id = %s""",
                    (dom, email, phone, contact, country, country, city, gz_uuid, gz_code, owner_name,
                     note, note, json.dumps(prof, ensure_ascii=False), lid),
                )
            else:
                prof = {k: {"v": v, "c": "f" if v else "u"} for k, v in
                        [("name", name), ("site", dom), ("country", country), ("email", email),
                         ("phone", phone), ("contact", contact), ("address", address)]}
                cur.execute(
                    """INSERT INTO crm_leads
                       (name, country, city, tz_offset, lang, domain, email, phone, contact, source, status,
                        in_crm, gz_sync_status, gz_customer_uuid, gz_customer_code, gz_owner_name,
                        review_note, profile_json, research_status, updated_at)
                       VALUES (%s,%s,%s,0,'英语',%s,%s,%s,%s,'广州CRM自建','confirmed',
                               TRUE,'synced',%s,%s,%s,%s,%s::jsonb,'running',NOW())
                       RETURNING id""",
                    (name, country, city, dom, email, phone, contact, gz_uuid, gz_code, owner_name,
                     note, json.dumps(prof, ensure_ascii=False)),
                )
                lid, created = int(cur.fetchone()["id"]), True
        conn.commit()
    asyncio.create_task(run_deep_research(lid))
    await emit_event("lead", "research", lid, "run", f"收到广州CRM背调指令：{name}（{gz_code or '自建客户'}）")
    return {"lead_id": lid, "research_status": "running", "already_running": False, "created_lead": created}


@router.get("/erp/research-requests/{lead_id}/status")
def get_crm_research_status(lead_id: int, _tok: str = Depends(require_sync_token)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, name, research_status, gz_sync_status, researched_at,
                          COALESCE(research_json->>'error', '') AS err
                   FROM crm_leads WHERE id = %s""",
                (lead_id,),
            )
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Lead not found")
    ra = row.get("researched_at")
    return {
        "lead_id": int(row["id"]),
        "research_status": row["research_status"],
        "gz_sync_status": row["gz_sync_status"],
        "error": row.get("err") or "",
        "researched_at": ra.isoformat() if isinstance(ra, datetime) else None,
        "live": list_live().get(str(lead_id)),
    }
