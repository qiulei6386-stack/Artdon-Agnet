"""Sync and match real product families from https://artdonlighting.com."""
import asyncio
from html import unescape
import re
from typing import Any
from urllib.parse import urlparse
import httpx
from .db import pool
from .events import emit_event

SITEMAP_URL = "https://artdonlighting.com/sitemap.php"
UA = "Mozilla/5.0 (compatible; ArtdonCatalogBot/1.0; +https://raxlio.com)"


def _clean_tag(html: str, pattern: str) -> str:
    m = re.search(pattern, html, re.I | re.S)
    if not m:
        return ""
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip()


async def _fetch_product(client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str, category: str, slug: str) -> dict[str, str] | None:
    async with sem:
        try:
            r = await client.get(url)
            if r.status_code >= 400:
                return None
            html = r.text[:250_000]
            title = _clean_tag(html, r"<title[^>]*>(.*?)</title>")
            name = re.sub(r"\s*\|\s*Artdon Lighting.*$", "", title, flags=re.I).strip() or slug.replace("-", " ").title()
            h1 = _clean_tag(html, r"<h1[^>]*>(.*?)</h1>")
            m_desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)["\']', html, re.I)
            summary = re.sub(r"\s+", " ", unescape(m_desc.group(1))).strip() if m_desc else ""
            return {
                "slug": f"{category}/{slug}",
                "category": category,
                "name": name[:140],
                "headline": (h1 or name)[:180],
                "summary": summary[:400],
                "url": str(r.url),
            }
        except Exception:
            return None


async def sync_artdon_catalog() -> dict[str, Any]:
    async with httpx.AsyncClient(follow_redirects=True, timeout=15.0, headers={"User-Agent": UA}) as client:
        sm_resp = await client.get(SITEMAP_URL)
        sm_resp.raise_for_status()
        locs = re.findall(r"<loc>(.*?)</loc>", sm_resp.text)

        targets: list[tuple[str, str, str]] = []
        seen: set[str] = set()
        for u in locs:
            parts = urlparse(u.strip()).path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "products":
                cat, slug = parts[1], parts[2]
                key = f"{cat}/{slug}"
                if key not in seen:
                    seen.add(key)
                    targets.append((u.strip(), cat, slug))

        sem = asyncio.Semaphore(8)
        results = await asyncio.gather(*[_fetch_product(client, sem, u, cat, sl) for u, cat, sl in targets])

    items = [x for x in results if x]
    cats = sorted({x["category"] for x in items})
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for it in items:
                cur.execute(
                    """INSERT INTO product_catalog (slug, category, name, headline, summary, url, updated_at)
                       VALUES (%s, %s, %s, %s, %s, %s, NOW())
                       ON CONFLICT (slug) DO UPDATE SET
                         category = EXCLUDED.category,
                         name = EXCLUDED.name,
                         headline = EXCLUDED.headline,
                         summary = EXCLUDED.summary,
                         url = EXCLUDED.url,
                         updated_at = NOW()""",
                    (it["slug"], it["category"], it["name"], it["headline"], it["summary"], it["url"]),
                )
        conn.commit()
    await emit_event("lead", "catalog", "artdonlighting.com", "done", f"已从 artdonlighting.com 同步 {len(items)} 款产品（{len(cats)} 个分类）")
    return {"synced": len(items), "categories": cats}


def pick_matching_products(lead: dict, limit: int = 3) -> list[dict[str, str]]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT slug, category, name, headline, summary, url FROM product_catalog ORDER BY slug")
            all_rows = cur.fetchall()
    if not all_rows:
        return []

    prof = lead.get("profile_json") or {}
    text_blob = " ".join([
        str(lead.get("ai_note") or ""),
        str((prof.get("biz") or {}).get("v") or ""),
        str((prof.get("fit") or {}).get("v") or ""),
        str((prof.get("suggested_product") or {}).get("v") or ""),
    ]).lower()

    cat_hints = {
        "track-lights": ["track", "spotlight", "导轨", "射灯", "retail", "showroom", "shop", "商业"],
        "downlights": ["downlight", "recessed", "筒灯", "hotel", "office", "ceiling", "工程"],
        "magnetic-systems": ["magnetic", "low-voltage", "磁吸", "轨道", "interior", "design"],
        "linear-lighting": ["linear", "线条", "office", "architectural"],
        "surface-pendant-lights": ["pendant", "surface", "吊灯", "明装"],
        "outdoor-lighting": ["outdoor", "facade", "landscape", "户外"],
    }

    scored: list[tuple[int, str, dict[str, str]]] = []
    for row in all_rows:
        score = 0
        cat = row["category"]
        for kw in cat_hints.get(cat, []):
            if kw in text_blob:
                score += 3
        if cat in ("track-lights", "downlights", "magnetic-systems"):
            score += 2
        hay = f"{row['name']} {row['headline']} {row['summary']}".lower()
        for kw in ("commercial", "retail", "architectural", "low-glare", "track", "downlight", "magnetic"):
            if kw in hay:
                score += 1
        scored.append((score, row["slug"], dict(row)))

    scored.sort(key=lambda x: (-x[0], x[1]))
    picked: list[dict[str, str]] = []
    used_cats: set[str] = set()
    for _, _, item in scored:
        if item["category"] not in used_cats:
            picked.append(item)
            used_cats.add(item["category"])
        if len(picked) >= limit:
            break
    if len(picked) < limit:
        for _, _, item in scored:
            if item not in picked:
                picked.append(item)
            if len(picked) >= limit:
                break
    return picked
