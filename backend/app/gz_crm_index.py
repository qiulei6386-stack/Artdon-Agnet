"""Read-only index of Guangzhou real CRM (new_erp) customers + dedup/tagging helpers."""
import json
import re
from typing import Any
from .crawler import is_blocked_directory, normalize_domain
from .db import pool

COUNTRY_TO_ISO = {
    "vietnam": "VN", "thailand": "TH", "singapore": "SG", "malaysia": "MY",
    "indonesia": "ID", "philippines": "PH", "germany": "DE", "united kingdom": "GB",
    "uk": "GB", "united states": "US", "usa": "US", "australia": "AU",
    "uae": "AE", "united arab emirates": "AE", "saudi arabia": "SA",
    "japan": "JP", "south korea": "KR", "korea": "KR", "india": "IN",
    "france": "FR", "china": "CN", "hong kong": "HK", "taiwan": "TW",
}
FREE_MAIL_DOMAINS = frozenset({
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com",
    "icloud.com", "qq.com", "163.com", "126.com", "foxmail.com", "protonmail.com", "ymail.com",
    "linktr.ee", "beacons.ai", "taplink.cc", "bio.site", "carrd.co", "bit.ly", "tinyurl.com",
})
GENERIC_NAMES = frozenset({
    "lighting", "light", "lights", "led", "electric", "electrical",
    "design", "studio", "group", "trading", "international", "solutions", "technology",
})
SUFFIX_RE = re.compile(
    r"\b(?:co\.?,?\s*ltd\.?|limited|pte\.?\s*ltd\.?|sdn\.?\s*bhd\.?|bhd\.?|jsc|"
    r"joint\s+stock\s+company|llc|inc\.?|corp\.?|corporation|gmbh|tnhh|company|co\.?|ltd\.?)\b",
    re.I,
)
VI_PREFIX_RE = re.compile(r"\b(?:công\s*ty|cong\s*ty)\b", re.I)

_COLS = "gz_id, public_id, code, name, name_en, domain, country_code, owner_name, grade"


def migrate_gz_crm(cur: Any) -> None:
    cur.execute(
        """CREATE TABLE IF NOT EXISTS gz_crm_customers (
               gz_id INT PRIMARY KEY,
               public_id TEXT NOT NULL DEFAULT '',
               code TEXT NOT NULL DEFAULT '',
               name TEXT NOT NULL DEFAULT '',
               name_en TEXT NOT NULL DEFAULT '',
               norm_name TEXT NOT NULL DEFAULT '',
               norm_name_en TEXT NOT NULL DEFAULT '',
               country_code TEXT NOT NULL DEFAULT '',
               domain TEXT NOT NULL DEFAULT '',
               grade TEXT NOT NULL DEFAULT '',
               owner_name TEXT NOT NULL DEFAULT '',
               status TEXT NOT NULL DEFAULT '',
               emails_json JSONB NOT NULL DEFAULT '[]'::jsonb,
               phones_json JSONB NOT NULL DEFAULT '[]'::jsonb,
               synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
           )"""
    )
    for sql in (
        "CREATE INDEX IF NOT EXISTS idx_gz_crm_domain ON gz_crm_customers (domain) WHERE domain <> ''",
        "CREATE INDEX IF NOT EXISTS idx_gz_crm_norm_name ON gz_crm_customers (norm_name) WHERE norm_name <> ''",
        "CREATE INDEX IF NOT EXISTS idx_gz_crm_norm_name_en ON gz_crm_customers (norm_name_en) WHERE norm_name_en <> ''",
        "CREATE INDEX IF NOT EXISTS idx_gz_crm_emails ON gz_crm_customers USING gin (emails_json)",
        "CREATE INDEX IF NOT EXISTS idx_gz_crm_phones ON gz_crm_customers USING gin (phones_json)",
    ):
        cur.execute(sql)


def clean_crm_domain(raw: str) -> str:
    dom = normalize_domain(raw or "")
    if not dom or dom in FREE_MAIL_DOMAINS or is_blocked_directory(dom):
        return ""
    return dom


def norm_company_name(raw: str) -> str:
    s = str(raw or "").strip().lower()
    if not s:
        return ""
    s = VI_PREFIX_RE.sub(" ", s)
    s = SUFFIX_RE.sub(" ", s)
    s = re.sub(r"[^\w\s]", " ", s).replace("_", " ")
    out = re.sub(r"\s+", " ", s).strip()
    if len(out) < 4 or out in GENERIC_NAMES:
        return ""
    return out


def clean_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    return digits if len(digits) >= 8 else ""


def _fmt_match(row: dict[str, Any], match_by: str) -> dict[str, Any]:
    return {
        "gz_id": int(row["gz_id"]),
        "public_id": row.get("public_id") or "",
        "code": row.get("code") or "",
        "name": row.get("name") or row.get("name_en") or "",
        "domain": row.get("domain") or "",
        "country_code": row.get("country_code") or "",
        "owner_name": row.get("owner_name") or "",
        "grade": row.get("grade") or "",
        "match_by": match_by,
    }


def match_gz_customer(cur: Any, *, domain: str = "", name: str = "",
                      emails: list[str] | None = None, phones: list[str] | None = None) -> dict[str, Any] | None:
    dom = clean_crm_domain(domain)
    if dom:
        cur.execute(f"SELECT {_COLS} FROM gz_crm_customers WHERE domain = %s LIMIT 1", (dom,))
        row = cur.fetchone()
        if row:
            return _fmt_match(row, "官网域名一致")
    nn = norm_company_name(name)
    if nn:
        cur.execute(f"SELECT {_COLS} FROM gz_crm_customers WHERE norm_name = %s OR norm_name_en = %s LIMIT 1", (nn, nn))
        row = cur.fetchone()
        if row:
            return _fmt_match(row, "公司名称一致")
    for e in (emails or [])[:5]:
        em = str(e or "").strip().lower()
        if "@" in em:
            cur.execute(f"SELECT {_COLS} FROM gz_crm_customers WHERE emails_json ? %s LIMIT 1", (em,))
            row = cur.fetchone()
            if row:
                return _fmt_match(row, f"邮箱一致（{em}）")
    for p in (phones or [])[:5]:
        dg = clean_phone(p)
        if dg:
            cur.execute(f"SELECT {_COLS} FROM gz_crm_customers WHERE phones_json ? %s LIMIT 1", (dg,))
            row = cur.fetchone()
            if row:
                return _fmt_match(row, f"电话一致（{p}）")
    return None


def tag_existing_crm_leads(cur: Any) -> list[int]:
    cur.execute(
        """SELECT id, name, domain, email, phone, gz_sync_status, gz_customer_code, research_json
           FROM crm_leads WHERE gz_sync_status <> 'synced' ORDER BY id"""
    )
    leads = cur.fetchall()
    newly_tagged: list[int] = []
    for ld in leads:
        rj = ld.get("research_json") or {}
        cv = rj.get("contacts_verified") or {}
        emails = list(dict.fromkeys([e for e in ([ld.get("email")] + (cv.get("emails") or [])) if e]))
        phones = list(dict.fromkeys([p for p in ([ld.get("phone")] + (cv.get("phones") or [])) if p]))
        gz = match_gz_customer(cur, domain=ld.get("domain") or "", name=ld.get("name") or "", emails=emails, phones=phones)
        if not gz:
            continue
        if ld.get("gz_sync_status") != "linked_existing" or not (ld.get("gz_customer_code") or ""):
            cur.execute(
                """UPDATE crm_leads
                   SET gz_sync_status='linked_existing', gz_customer_code=%s, gz_customer_uuid=%s,
                       gz_owner_name=%s, updated_at=NOW()
                   WHERE id=%s""",
                (gz["code"][:40], gz["public_id"][:60], (gz["owner_name"] or "SUKIE")[:60], ld["id"]),
            )
            newly_tagged.append(int(ld["id"]))
    return newly_tagged


def sync_gz_customers_snapshot(items: list[dict[str, Any]], prune: bool = True, active_ids: list[int] | None = None) -> dict[str, Any]:
    rows, ids, with_dom = [], [], 0
    for c in items:
        gid = int(c.get("gz_id") or 0)
        if gid <= 0:
            continue
        dom = clean_crm_domain(c.get("domain") or "")
        if dom:
            with_dom += 1
        nm = str(c.get("name") or "").strip()[:180]
        ne = str(c.get("name_en") or "").strip()[:180]
        em_list = list(dict.fromkeys(str(e).strip().lower()[:140] for e in (c.get("emails") or []) if "@" in str(e)))[:6]
        ph_list = list(dict.fromkeys(dg for dg in (clean_phone(p) for p in (c.get("phones") or [])) if dg))[:6]
        ids.append(gid)
        rows.append((
            gid, str(c.get("public_id") or "")[:64], str(c.get("code") or "")[:40], nm, ne,
            norm_company_name(nm), norm_company_name(ne), str(c.get("country_code") or "").upper()[:8],
            dom[:120], str(c.get("grade") or "")[:8], str(c.get("owner_name") or "").strip()[:60],
            str(c.get("status") or "")[:24], json.dumps(em_list, ensure_ascii=False), json.dumps(ph_list, ensure_ascii=False),
        ))
    newly: list[int] = []
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if rows:
                cur.executemany(
                    """INSERT INTO gz_crm_customers
                       (gz_id, public_id, code, name, name_en, norm_name, norm_name_en,
                        country_code, domain, grade, owner_name, status, emails_json, phones_json, synced_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,NOW())
                       ON CONFLICT (gz_id) DO UPDATE SET
                         public_id=EXCLUDED.public_id, code=EXCLUDED.code, name=EXCLUDED.name, name_en=EXCLUDED.name_en,
                         norm_name=EXCLUDED.norm_name, norm_name_en=EXCLUDED.norm_name_en,
                         country_code=EXCLUDED.country_code, domain=EXCLUDED.domain, grade=EXCLUDED.grade,
                         owner_name=EXCLUDED.owner_name, status=EXCLUDED.status,
                         emails_json=EXCLUDED.emails_json, phones_json=EXCLUDED.phones_json, synced_at=NOW()""",
                    rows,
                )
            if prune:
                keep_ids = [int(x) for x in (active_ids or ids) if int(x) > 0]
                if len(keep_ids) >= 10:
                    cur.execute("DELETE FROM gz_crm_customers WHERE NOT (gz_id = ANY(%s))", (keep_ids,))
                newly = tag_existing_crm_leads(cur)
            cur.execute("SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE domain <> '') AS wd FROM gz_crm_customers")
            st = cur.fetchone() or {}
            cur.execute("SELECT COUNT(*) AS n FROM crm_leads WHERE gz_sync_status IN ('synced', 'linked_existing')")
            matched = int((cur.fetchone() or {}).get("n") or 0)
        conn.commit()
    return {
        "ok": True,
        "synced": int(st.get("total") or len(ids)),
        "chunk": len(ids),
        "with_domain": int(st.get("wd") or with_dom),
        "matched_leads": matched,
        "newly_tagged_ids": newly,
    }


def load_gz_lookup(country: str = "") -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], list[str], list[str]]:
    iso = COUNTRY_TO_ISO.get((country or "").strip().lower(), "")
    dom_map: dict[str, dict[str, Any]] = {}
    name_map: dict[str, dict[str, Any]] = {}
    pri_doms, rest_doms, pri_names, rest_names = [], [], [], []
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {_COLS}, norm_name, norm_name_en FROM gz_crm_customers ORDER BY gz_id DESC")
            rows = cur.fetchall()
    for r in rows:
        info = _fmt_match(r, "")
        same = bool(iso) and (r.get("country_code") or "").upper() == iso
        dom = (r.get("domain") or "").strip().lower()
        if dom and dom not in dom_map:
            dom_map[dom] = info
            (pri_doms if same else rest_doms).append(dom)
        for key in (r.get("norm_name") or "", r.get("norm_name_en") or ""):
            if key and key not in name_map:
                name_map[key] = info
        nm = (r.get("name_en") or r.get("name") or "").strip()
        if nm:
            (pri_names if same else rest_names).append(nm[:60])
    return dom_map, name_map, pri_doms + rest_doms, pri_names + rest_names


def gz_crm_index_stats() -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE domain <> '') AS with_domain, MAX(synced_at) AS last_synced_at FROM gz_crm_customers")
            st = cur.fetchone() or {}
            cur.execute("SELECT COUNT(*) AS n FROM crm_leads WHERE gz_sync_status IN ('synced', 'linked_existing')")
            matched = int((cur.fetchone() or {}).get("n") or 0)
    ts = st.get("last_synced_at")
    return {
        "total": int(st.get("total") or 0),
        "with_domain": int(st.get("with_domain") or 0),
        "matched_leads": matched,
        "last_synced_at": ts.isoformat() if ts else None,
    }
