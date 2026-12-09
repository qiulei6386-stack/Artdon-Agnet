"""Zero-cost ($0) deep customer intelligence: RDAP/MX health, PDF catalog parser, corporate registry & hiring/project signals."""
import asyncio
from datetime import datetime, timezone
from io import BytesIO
import json
import re
from typing import Any
from urllib.parse import unquote, urljoin, urlparse
import httpx
from pypdf import PdfReader
from .crawler import normalize_domain
from .db import pool

CHIPS = ("CREE", "CITIZEN", "OSRAM", "BRIDGELUX", "LUMILEDS", "NICHIA", "SAMSUNG", "SEOUL", "EPISTAR", "SANAN")
DRIVERS = ("TRIDONIC", "PHILIPS", "OSRAM", "LIFUD", "MEAN WELL", "MEANWELL", "INVENTRONICS", "EAGLERISE", "BOKE", "TCI", "HEP", "KGP")
CONTROLS = ("DALI", "0-10V", "1-10V", "TRIAC", "CASAMBI", "ZIGBEE", "TUYA", "BLUETOOTH MESH", "DMX512")
SPEC_RES = (
    re.compile(r"\bCRI\s*(?:>=|>|≥|:)?\s*(?:80|85|90|92|95|97|98)\b", re.I),
    re.compile(r"\bRa\s*(?:>=|>|≥|:)?\s*(?:80|85|90|92|95|97|98)\b", re.I),
    re.compile(r"\bUGR\s*<?\s*(?:16|19|22)\b", re.I),
    re.compile(r"\bIP\s*(?:20|40|44|54|65|66|67)\b", re.I),
    re.compile(r"\b48\s*V(?:DC)?\b", re.I),
)
PDF_HREF_RE = re.compile(r'href=["\']([^"\'#]+\.pdf(?:\?[^"\'#]*)?)["\']', re.I)
PDF_PRI_RE = re.compile(r"catalog|catalogue|brochure|spec|datasheet|product|lighting|download|profile|tai-lieu", re.I)
UA = {"User-Agent": "Mozilla/5.0 (compatible; ArtdonIntelBot/1.0)"}

REGISTRY_HINTS = {
    "vietnam": "Search Vietnam business registry (Mã số thuế / MST, masothue.com, hosocongty.vn) for exact Tax ID (MST), Legal Representative (Người đại diện), founding date, status, and registered address.",
    "singapore": "Search Singapore ACRA / BizFile / sgpbusiness for exact UEN, company status, incorporation date, and directors.",
    "malaysia": "Search Malaysia SSM / CTOS / Malaysian business directories for Sdn Bhd registration number, incorporation date, and directors.",
    "thailand": "Search Thailand DBD / dataforthai for 13-digit Juristic Person ID, registration date, and authorized directors.",
    "egypt": "Search Egypt Commercial Registry / Tax Registration / GAFI / business directories for registration ID, legal representative, founding date, and registered address.",
    "morocco": "Search Morocco RC (Registre du Commerce) / ICE / Charika.ma / Kerix for exact RC/ICE number, manager/gérant, founding date, and address.",
    "tunisia": "Search Tunisia RNE (Registre National des Entreprises) / Tunindex / business directories for RNE/MF ID, legal representative, and address.",
    "saudi arabia": "Search Saudi Arabia Ministry of Commerce / CR (Commercial Registration) / Maroof / Wathq / Chambers for exact CR number, directors, and Riyadh/city address.",
}


def _classify_mx(hosts: list[str]) -> str:
    joined = " ".join(hosts).lower()
    if "google.com" in joined or "googlemail.com" in joined:
        return "Google Workspace 企业邮"
    if "outlook.com" in joined or "protection.outlook.com" in joined:
        return "Microsoft 365 企业邮"
    if "zoho." in joined:
        return "Zoho Mail 企业邮"
    if "qq.com" in joined or "mxhichina.com" in joined or "qiye.aliyun.com" in joined or "163.com" in joined:
        return "腾讯 / 阿里 / 网易企业邮"
    if "cloudflare.net" in joined or "protonmail.ch" in joined:
        return "Cloudflare / Proton 邮箱"
    return "自建 / 第三方企业邮" if hosts else "未检测到 MX 记录"


async def _fetch_domain_health(domain: str) -> dict[str, Any]:
    out: dict[str, Any] = {"domain": domain, "registered_at": "", "age_years": None, "registrar": "", "has_mx": False, "mx_hosts": [], "mail_provider": ""}
    if not domain:
        return out
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=True, headers=UA) as client:
            rdap_res, mx_res = await asyncio.gather(
                client.get(f"https://rdap.org/domain/{domain}"),
                client.get("https://dns.google/resolve", params={"name": domain, "type": "MX"}),
                return_exceptions=True,
            )
        if isinstance(rdap_res, httpx.Response) and rdap_res.status_code == 200:
            rd = rdap_res.json() or {}
            for ev in rd.get("events") or []:
                if ev.get("eventAction") == "registration" and ev.get("eventDate"):
                    ds = str(ev["eventDate"])[:10]
                    out["registered_at"] = ds
                    try:
                        dt = datetime.fromisoformat(ds).replace(tzinfo=timezone.utc)
                        out["age_years"] = max(0.0, round((datetime.now(timezone.utc) - dt).days / 365.25, 1))
                    except Exception:
                        pass
                    break
            for ent in rd.get("entities") or []:
                if "registrar" in (ent.get("roles") or []):
                    for row in (ent.get("vcardArray") or [None, []])[1]:
                        if isinstance(row, list) and len(row) >= 4 and row[0] == "fn":
                            out["registrar"] = str(row[3])[:80]
                            break
        if isinstance(mx_res, httpx.Response) and mx_res.status_code == 200:
            ans = (mx_res.json() or {}).get("Answer") or []
            hosts = [str(a.get("data") or "").split()[-1].rstrip(".") for a in ans if a.get("type") == 15 and a.get("data")]
            out["mx_hosts"] = hosts[:3]
            out["has_mx"] = bool(hosts)
            out["mail_provider"] = _classify_mx(hosts)
    except Exception:
        pass
    return out


async def _parse_catalog_pdfs(pdf_urls: list[str], site_url: str) -> dict[str, Any]:
    urls = [u for u in (pdf_urls or []) if u][:4]
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers=UA) as client:
            if not urls and site_url:
                base = site_url if "://" in site_url else f"https://{site_url}"
                r = await client.get(base)
                if r.status_code == 200 and "html" in r.headers.get("content-type", "").lower():
                    found = [urljoin(str(r.url), unquote(m.group(1))) for m in PDF_HREF_RE.finditer(r.text)]
                    found = list(dict.fromkeys(u for u in found if u.startswith("http")))
                    found.sort(key=lambda u: 0 if PDF_PRI_RE.search(u) else 1)
                    urls = found[:3]
            if not urls:
                return {"status": "no_pdf", "pdfs": [], "chips": [], "drivers": [], "controls": [], "specs": []}

            parsed, blobs = [], []
            for u in urls[:3]:
                if len(parsed) >= 2:
                    break
                try:
                    pr = await client.get(u, timeout=15.0)
                    ct = pr.headers.get("content-type", "").lower()
                    if pr.status_code != 200 or len(pr.content) > 6 * 1024 * 1024:
                        continue
                    if "pdf" not in ct and not pr.content[:5].startswith(b"%PDF-"):
                        continue
                    reader = PdfReader(BytesIO(pr.content))
                    pages = len(reader.pages)
                    txt = "\n".join((reader.pages[i].extract_text() or "") for i in range(min(pages, 8)))
                    fname = urlparse(u).path.rsplit("/", 1)[-1][:60] or "catalog.pdf"
                    parsed.append({"url": u[:260], "name": unquote(fname), "pages": pages})
                    if txt.strip():
                        blobs.append(txt[:30000])
                except Exception:
                    continue
    except Exception:
        return {"status": "error", "pdfs": [], "chips": [], "drivers": [], "controls": [], "specs": []}

    if not parsed:
        return {"status": "no_pdf", "pdfs": [], "chips": [], "drivers": [], "controls": [], "specs": []}
    full_txt = "\n".join(blobs)
    chips = [c for c in CHIPS if re.search(rf"\b{re.escape(c)}\b", full_txt, re.I)]
    drivers = [d for d in DRIVERS if re.search(rf"\b{re.escape(d)}\b", full_txt, re.I)]
    controls = [c for c in CONTROLS if re.search(rf"\b{re.escape(c)}\b", full_txt, re.I)]
    specs: list[str] = []
    for pat in SPEC_RES:
        for m in pat.finditer(full_txt):
            val = re.sub(r"\s+", "", m.group(0)).upper()
            if val not in specs:
                specs.append(val)
    return {"status": "ok", "pdfs": parsed, "chips": chips[:8], "drivers": drivers[:8], "controls": controls[:8], "specs": specs[:10]}


def _normalize_external_registry(ext: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(ext, dict) or not ext:
        return {"status": "skipped", "registry": {}, "hiring": [], "project_signals": []}
    reg = ext.get("registry") if isinstance(ext.get("registry"), dict) else {}
    return {
        "status": str(ext.get("status") or "ok"),
        "registry": {k: str(reg.get(k) or "").strip()[:220] for k in ("reg_id", "legal_rep", "founded_date", "reg_status", "reg_address", "source_url")},
        "hiring": [str(x).strip()[:160] for x in (ext.get("hiring") or []) if str(x).strip()][:4],
        "project_signals": [str(x).strip()[:180] for x in (ext.get("project_signals") or []) if str(x).strip()][:4],
    }


async def fetch_free_deep_intel(
    lead: dict[str, Any],
    pdf_urls: list[str] | None = None,
    external_registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    site = str(lead.get("domain") or (lead.get("profile_json") or {}).get("site", {}).get("v") or "").strip()
    dom = normalize_domain(site)
    dom_h, pdfs = await asyncio.gather(_fetch_domain_health(dom), _parse_catalog_pdfs(pdf_urls or [], site))
    reg_sig = _normalize_external_registry(external_registry)
    return {"fetched_at": datetime.now(timezone.utc).isoformat(), "domain_health": dom_h, "pdf_catalog": pdfs, **reg_sig}


def merge_free_intel(research: dict[str, Any], free_intel: dict[str, Any]) -> None:
    research["free_intel"] = free_intel
    cp = research.setdefault("company_profile", {})
    reg = free_intel.get("registry") or {}
    rep = reg.get("legal_rep") or ""
    dm_cur = str(cp.get("decision_makers") or "").strip()
    if rep and rep.lower() not in dm_cur.lower():
        prefix = f"法定代表人：{rep}" + (f"（税号/注册号 {reg['reg_id']}）" if reg.get("reg_id") else "")
        cp["decision_makers"] = prefix if (not dm_cur or dm_cur in ("未查到", "未查到（待核实）", "Not found")) else f"{prefix}；{dm_cur}"[:280]
    if not cp.get("founded_year") and reg.get("founded_date"):
        cp["founded_year"] = reg["founded_date"]
    if not cp.get("headquarters_address") and reg.get("reg_address"):
        cp["headquarters_address"] = reg["reg_address"]
