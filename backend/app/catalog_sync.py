"""Sync and match real product families, photos, specs, catalogues, and projects from https://artdonlighting.com."""
import asyncio
from html import unescape
import json
import re
from typing import Any
from urllib.parse import urljoin, urlparse
import httpx
from .db import pool
from .events import emit_event

BASE_URL = "https://artdonlighting.com/"
SITEMAP_URL = "https://artdonlighting.com/sitemap.php"
UA = "Mozilla/5.0 (compatible; ArtdonCatalogBot/1.0; +https://raxlio.com)"
IMG_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.I)
PDF_RE = re.compile(r'href=["\']([^"\']*uploads/website/downloads/[^"\']*\.pdf)["\']', re.I)


def _clean_tag(html: str, pattern: str) -> str:
    m = re.search(pattern, html, re.I | re.S)
    if not m:
        return ""
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip()


def _extract_specs(html: str) -> dict[str, str]:
    specs: dict[str, str] = {}
    idx = html.find("Key Specifications")
    if idx >= 0:
        chunk = re.split(r"</div>|</p>|<a\b", html[idx : idx + 1600], maxsplit=1)[0]
        for line in re.split(r"<br\s*/?>|\n", chunk, flags=re.I):
            clean = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", line))).strip()
            if ":" in clean and "Key Specifications" not in clean:
                k, v = clean.split(":", 1)
                k, v = k.strip()[:40], v.strip()[:140]
                if k and v and k not in specs:
                    specs[k] = v

    if len(specs) < 3:
        text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " | ", html)))
        var_map = [("Power", r"Wattage:\s*\|\s*([^|]{2,28})"), ("Size", r"Size:\s*\|\s*([^|]{2,40})"), ("Lumen", r"Lumen Output:\s*\|\s*([^|]{2,40})"), ("Beam Angle", r"Beam Angle:\s*\|\s*([^|]{2,40})")]
        for label, pat in var_map:
            vals = []
            for m in re.findall(pat, text, re.I):
                val = m.strip()
                if val and val not in vals:
                    vals.append(val)
                if len(vals) >= 4:
                    break
            if vals and label not in specs:
                specs[label] = " / ".join(vals)
    return specs


async def _fetch_product(client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str, category: str, slug: str) -> dict[str, Any] | None:
    async with sem:
        try:
            r = await client.get(url)
            if r.status_code >= 400:
                return None
            html = r.text[:350_000]
            title = _clean_tag(html, r"<title[^>]*>(.*?)</title>")
            name = re.sub(r"\s*\|\s*Artdon Lighting.*$", "", title, flags=re.I).strip() or slug.replace("-", " ").title()
            h1 = _clean_tag(html, r"<h1[^>]*>(.*?)</h1>")
            m_desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)["\']', html, re.I)
            summary = re.sub(r"\s+", " ", unescape(m_desc.group(1))).strip() if m_desc else ""
            imgs = [urljoin(BASE_URL, s) for s in IMG_RE.findall(html)]
            prod_imgs = [u for u in imgs if "/uploads/website/products/" in u and "dimensioned-technical-drawing" not in u and "cct-selector" not in u]
            scene_imgs = [u for u in imgs if "/uploads/website/projects/" in u]
            pdfs = [urljoin(BASE_URL, p) for p in PDF_RE.findall(html)]
            return {
                "slug": f"{category}/{slug}",
                "category": category,
                "name": name[:140],
                "headline": (h1 or name)[:180],
                "summary": summary[:400],
                "image_url": (prod_imgs[0] if prod_imgs else "")[:300],
                "scene_image_url": (scene_imgs[0] if scene_imgs else "")[:300],
                "catalogue_pdf_url": (pdfs[0] if pdfs else "")[:300],
                "specs_json": _extract_specs(html),
                "url": str(r.url),
            }
        except Exception:
            return None


def _detect_sector(blob: str) -> str:
    b = blob.lower()
    for sec, kws in [("retail", ("boutique", "retail", "mall", "duty free", "store", "shop")), ("hospitality", ("hotel", "resort", "hyatt", "restaurant")), ("office", ("office", "headquarter", "workspace")), ("museum", ("museum", "gallery", "exhibition")), ("airport", ("airport", "terminal"))]:
        if any(k in b for k in kws):
            return sec
    return "commercial"


async def _fetch_project(client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str, slug: str) -> dict[str, str] | None:
    async with sem:
        try:
            r = await client.get(url)
            if r.status_code >= 400:
                return None
            html = r.text[:300_000]
            h1 = _clean_tag(html, r"<h1[^>]*>(.*?)</h1>")
            title = re.sub(r"\s*\|\s*Artdon Lighting.*$", "", _clean_tag(html, r"<title[^>]*>(.*?)</title>"), flags=re.I).strip()
            name = (h1 or title or slug.replace("-", " ").title())[:140]
            m_desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)["\']', html, re.I)
            summary = re.sub(r"\s+", " ", unescape(m_desc.group(1))).strip() if m_desc else ""
            if not summary:
                for p_inner in re.findall(r"<p\b[^>]*>(.*?)</p>", html, re.I | re.S):
                    txt = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", p_inner))).strip()
                    if len(txt) > 55 and "cookie" not in txt.lower():
                        summary = txt[:320]
                        break
            imgs = [urljoin(BASE_URL, s) for s in IMG_RE.findall(html)]
            proj_imgs = [u for u in imgs if "/uploads/website/projects/" in u or "/uploads/website/banners/" in u]
            loc = name.split(",", 1)[1].strip() if "," in name else ""
            return {"slug": slug, "title": name, "sector": _detect_sector(name + " " + summary), "location": loc[:80], "summary": summary[:360], "image_url": (proj_imgs[0] if proj_imgs else "")[:300], "url": str(r.url)}
        except Exception:
            return None


async def sync_artdon_catalog() -> dict[str, Any]:
    async with httpx.AsyncClient(follow_redirects=True, timeout=15.0, headers={"User-Agent": UA}) as client:
        sm_resp = await client.get(SITEMAP_URL)
        sm_resp.raise_for_status()
        locs = re.findall(r"<loc>(.*?)</loc>", sm_resp.text)
        targets, seen, p_targets, p_seen = [], set(), [], set()
        for raw_u in locs:
            u = unescape(raw_u.strip())
            parts = urlparse(u).path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "products":
                key = f"{parts[1]}/{parts[2]}"
                if key not in seen:
                    seen.add(key)
                    targets.append((u, parts[1], parts[2]))
            elif len(parts) == 2 and parts[0] == "projects" and parts[1] not in p_seen:
                p_seen.add(parts[1])
                p_targets.append((u, parts[1]))
        sem = asyncio.Semaphore(8)
        items = [x for x in await asyncio.gather(*[_fetch_product(client, sem, u, c, s) for u, c, s in targets]) if x]
        projs = [x for x in await asyncio.gather(*[_fetch_project(client, sem, u, s) for u, s in p_targets]) if x]

    cats = sorted({x["category"] for x in items})
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for it in items:
                cur.execute(
                    """INSERT INTO product_catalog (slug, category, name, headline, summary, image_url, scene_image_url, catalogue_pdf_url, specs_json, url, updated_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,NOW())
                       ON CONFLICT (slug) DO UPDATE SET category=EXCLUDED.category,name=EXCLUDED.name,headline=EXCLUDED.headline,summary=EXCLUDED.summary,
                         image_url=EXCLUDED.image_url,scene_image_url=EXCLUDED.scene_image_url,catalogue_pdf_url=EXCLUDED.catalogue_pdf_url,
                         specs_json=EXCLUDED.specs_json,url=EXCLUDED.url,updated_at=NOW()""",
                    (it["slug"], it["category"], it["name"], it["headline"], it["summary"], it["image_url"], it["scene_image_url"], it["catalogue_pdf_url"], json.dumps(it["specs_json"], ensure_ascii=False), it["url"]),
                )
            for pj in projs:
                cur.execute(
                    """INSERT INTO artdon_projects (slug, title, sector, location, summary, image_url, url, updated_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,NOW())
                       ON CONFLICT (slug) DO UPDATE SET title=EXCLUDED.title,sector=EXCLUDED.sector,location=EXCLUDED.location,
                         summary=EXCLUDED.summary,image_url=EXCLUDED.image_url,url=EXCLUDED.url,updated_at=NOW()""",
                    (pj["slug"], pj["title"], pj["sector"], pj["location"], pj["summary"], pj["image_url"], pj["url"]),
                )
        conn.commit()
    await emit_event("lead", "catalog", "artdonlighting.com", "done", f"已同步 artdonlighting.com：{len(items)} 款产品（含图与参数）+ {len(projs)} 个工程案例")
    return {"synced": len(items), "projects_synced": len(projs), "categories": cats}


def _lead_blob(lead: dict) -> str:
    prof, rj = lead.get("profile_json") or {}, lead.get("research_json") or {}
    prods_txt = " ".join(str(p.get("name", "")) for p in (rj.get("website_products") or []))
    return " ".join([str(lead.get("country") or ""), str(lead.get("ai_note") or ""), str(rj.get("executive_summary") or ""), prods_txt, str((prof.get("biz") or {}).get("v") or ""), str((prof.get("suggested_product") or {}).get("v") or "")]).lower()


def pick_matching_products(lead: dict, limit: int = 3) -> list[dict[str, Any]]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT slug, category, name, headline, summary, image_url, scene_image_url, catalogue_pdf_url, specs_json, url FROM product_catalog ORDER BY slug")
            all_rows = cur.fetchall()
    if not all_rows:
        return []
    blob = _lead_blob(lead)
    hints = {"track-lights": ["track", "spotlight", "导轨", "射灯", "retail", "showroom", "shop"], "downlights": ["downlight", "recessed", "筒灯", "hotel", "office", "indoor"], "magnetic-systems": ["magnetic", "low-voltage", "磁吸", "轨道", "interior"], "linear-lighting": ["linear", "线条", "office", "architectural"], "surface-pendant-lights": ["pendant", "surface", "吊灯", "明装"], "outdoor-lighting": ["outdoor", "facade", "landscape", "户外"]}
    scored = []
    for row in all_rows:
        s = sum(3 for kw in hints.get(row["category"], []) if kw in blob)
        if row["category"] in ("track-lights", "downlights", "magnetic-systems"):
            s += 2
        if row.get("image_url"):
            s += 4
        if len(row.get("specs_json") or {}) >= 3:
            s += 3
        scored.append((s, row["slug"], dict(row)))
    scored.sort(key=lambda x: (-x[0], x[1]))
    picked, used_cats = [], set()
    for _, _, it in scored:
        if it["category"] not in used_cats:
            picked.append(it)
            used_cats.add(it["category"])
        if len(picked) >= limit:
            break
    for _, _, it in scored:
        if len(picked) >= limit:
            break
        if it not in picked:
            picked.append(it)
    return picked


def pick_matching_projects(lead: dict, limit: int = 3) -> list[dict[str, Any]]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT slug, title, sector, location, summary, image_url, url FROM artdon_projects WHERE image_url <> '' ORDER BY slug")
            rows = cur.fetchall()
    if not rows:
        return []
    blob = _lead_blob(lead)
    scored = []
    for r in rows:
        s = 0
        loc_blob = f"{r['title']} {r['location']}".lower()
        if any(k in loc_blob for k in ("singapore", "thailand", "manila", "jakarta", "philippines", "indonesia", "korea", "shanghai")):
            s += 3
        if r["sector"] in blob or any(k in blob for k in ("retail", "mall", "hotel", "commercial", "boutique", "office")):
            s += 2
        if r.get("summary"):
            s += 1
        scored.append((s, r["slug"], dict(r)))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [x[2] for x in scored[:limit]]
