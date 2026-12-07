"""Deep multi-page company website crawler extracting verified products, project cases, socials, and contacts."""
import asyncio
from html import unescape
from pathlib import Path
import re
from typing import Any
from urllib.parse import urljoin, urlparse
import httpx
from .crawler import _extract_contacts, _strip_html, is_blocked_directory, normalize_domain
from .site_images import download_thumbs, link_images, nearest_image, og_image, page_images

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
}
LINK_RE = re.compile(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.I | re.S)
HEADING_RE = re.compile(r"<h[2-4]\b[^>]*>(.*?)</h[2-4]>", re.I | re.S)
META_DESC_RE = re.compile(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)["\']', re.I)

CAT_PATTERNS = {
    "about": re.compile(r"about|company|profile|gioi-thieu|ve-chung-toi|tentang|เกี่ยวกับ", re.I),
    "contact": re.compile(r"contact|lien-he|lien_he|hubungi|ติดต่อ|showroom", re.I),
    "products": re.compile(r"product|catalog|san-pham|danh-muc|lighting|den-|track|downlight|spot|produk|สินค้า", re.I),
    "projects": re.compile(r"project|case|portfolio|du-an|cong-trinh|gallery|proyek|ผลงาน", re.I),
}
CAT_LIMITS = {"about": 2, "contact": 2, "products": 3, "projects": 3}

SOCIAL_HOSTS = (
    ("facebook", "facebook.com"),
    ("linkedin", "linkedin.com"),
    ("instagram", "instagram.com"),
    ("youtube", "youtube.com"),
    ("tiktok", "tiktok.com"),
    ("zalo", "zalo.me"),
)
SKIP_EXT_RE = re.compile(r"\.(?:jpg|jpeg|png|gif|svg|webp|pdf|zip|css|js|mp4|xml)$", re.I)
GENERIC_LABEL_RE = re.compile(
    r"^(?:home|trang chủ|contact|liên hệ|about|giới thiệu|read more|xem thêm|chi tiết|more|menu|cart|search|login|register|0|\d+)$",
    re.I,
)
# 导航 / 公司介绍类页面：不是产品，也不是案例
NON_ITEM_RE = re.compile(
    r"\b(?:about|contact|services?|partners?|news|blog|careers?|jobs|privacy|terms|policy|faq|how we work|process|team|history|"
    r"certificat\w*|download\w*|sitemap|login|account|cart|checkout|wishlist|home|all products|all projects|view all|learn more|"
    r"get in touch|enquir\w*|inquir\w*|subscribe|newsletter|area of applications?|establishment of design intent)\b|"
    r"gioi-thieu|giới thiệu|lien-he|liên hệ|tin tức|tuyển dụng|chính sách|tentang|hubungi|berita",
    re.I,
)
MAX_PHOTOS = 36


PDF_LINK_RE = re.compile(r"catalog|catalogue|brochure|spec|datasheet|product|lighting|download|profile|tai-lieu", re.I)


def _extract_pdf_urls(all_html: str, base_url: str) -> list[str]:
    scored: list[tuple[int, str]] = []
    seen: set[str] = set()
    for m in LINK_RE.finditer(all_html):
        href, txt = m.group(1).strip(), _strip_html(m.group(2))
        if ".pdf" not in href.lower():
            continue
        full = urljoin(base_url, href).split("#")[0]
        if not full.startswith("http") or full in seen:
            continue
        seen.add(full)
        sc = 0 if PDF_LINK_RE.search(full + " " + txt) else 1
        scored.append((sc, full))
    scored.sort(key=lambda x: x[0])
    return [u for _, u in scored[:4]]


def _extract_socials(html: str) -> list[dict[str, str]]:
    seen: set[str] = set()
    socials: list[dict[str, str]] = []
    for href, _ in LINK_RE.findall(html):
        u = unescape(href).strip()
        if not u.startswith(("http://", "https://")):
            continue
        host = (urlparse(u).hostname or "").lower()
        for plat, dom in SOCIAL_HOSTS:
            if host == dom or host.endswith("." + dom):
                clean_u = u.split("?")[0] if plat != "youtube" else u
                if not urlparse(clean_u).path.strip("/"):
                    break
                if clean_u not in seen:
                    seen.add(clean_u)
                    socials.append({"platform": plat, "url": clean_u[:220]})
                break
    return socials[:8]


def _pick_category_links(home_html: str, final_url: str, dom: str) -> dict[str, list[str]]:
    picked: dict[str, list[str]] = {k: [] for k in CAT_PATTERNS}
    seen_urls: set[str] = {final_url.rstrip("/")}
    for href, anchor in LINK_RE.findall(home_html):
        full = urljoin(final_url, unescape(href).strip()).split("#")[0]
        if SKIP_EXT_RE.search(urlparse(full).path) or normalize_domain(full) != dom:
            continue
        norm_u = full.rstrip("/")
        if norm_u in seen_urls:
            continue
        anchor_txt = _strip_html(anchor)
        probe = f"{urlparse(full).path} {anchor_txt}"
        for cat, pat in CAT_PATTERNS.items():
            if len(picked[cat]) < CAT_LIMITS[cat] and pat.search(probe):
                picked[cat].append(full)
                seen_urls.add(norm_u)
                break
    return picked


def _extract_page_items(pages: list[tuple[str, str]], dom: str, limit: int) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    seen_names: set[str] = set()
    for page_url, raw_html in pages:
        html = re.sub(r"<(?:nav|header|footer)\b[^>]*>.*?</(?:nav|header|footer)>", " ", raw_html, flags=re.I | re.S)
        if len(html.strip()) < 200:
            html = raw_html
        for href, anchor in LINK_RE.findall(html):
            name = _strip_html(anchor)
            if len(name) < 4 or len(name) > 90 or GENERIC_LABEL_RE.match(name):
                continue
            full = urljoin(page_url, unescape(href).strip()).split("#")[0]
            if SKIP_EXT_RE.search(urlparse(full).path) or normalize_domain(full) != dom:
                continue
            if full.rstrip("/") == page_url.rstrip("/") or urlparse(full).path in ("", "/"):
                continue
            if NON_ITEM_RE.search(name) or NON_ITEM_RE.search(urlparse(full).path.replace("-", " ")):
                continue
            key = name.lower()
            if key not in seen_names:
                seen_names.add(key)
                items.append({"name": name, "url": full[:260], "snippet": "", "page": page_url, "pos": -1})
            if len(items) >= limit:
                return items
        for h_m in HEADING_RE.finditer(html):
            name = _strip_html(h_m.group(1))
            if len(name) < 4 or len(name) > 90 or GENERIC_LABEL_RE.match(name) or NON_ITEM_RE.search(name):
                continue
            key = name.lower()
            if key not in seen_names:
                seen_names.add(key)
                items.append({"name": name, "url": page_url[:260], "snippet": "", "page": page_url, "pos": h_m.start()})
            if len(items) >= limit:
                return items
    return items


def _attach_image_sources(items: list[dict[str, Any]], pages: list[tuple[str, str]], used: set[str]) -> None:
    """Give each item the photo shown in its own card (same link), or the photo nearest to its heading."""
    by_page = {u: h for u, h in pages}
    link_map: dict[str, str] = {}
    imgs_by_page: dict[str, list[dict[str, Any]]] = {}
    for u, h in pages:
        for k, v in link_images(h, u).items():
            link_map.setdefault(k, v)
        imgs_by_page[u] = page_images(h, u)
    for it in items:
        src = link_map.get(it["url"].rstrip("/"), "")
        if (not src or src in used) and it.get("pos", -1) >= 0 and it.get("page") in by_page:
            src = nearest_image(imgs_by_page[it["page"]], it["pos"], used)
        if src and src not in used:
            used.add(src)
            it["image_src"] = src


async def _fetch_page(client: httpx.AsyncClient, url: str) -> tuple[str, str] | None:
    try:
        resp = await client.get(url)
        if resp.status_code >= 400:
            return None
        ctype = (resp.headers.get("content-type") or "").lower()
        if ctype and "html" not in ctype and "text" not in ctype:
            return None
        return str(resp.url), resp.text[:450_000]
    except Exception:
        return None


async def _collect_photos(
    client: httpx.AsyncClient, img_dir: Path, final_url: str, home_html: str,
    pages_by_cat: dict[str, list[tuple[str, str]]], products: list[dict[str, Any]], projects: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Attach a real photo to each product / project found and gather the remaining site photos as a gallery."""
    used: set[str] = set()
    home = [(final_url, home_html)]
    _attach_image_sources(projects, pages_by_cat["projects"] + home, used)
    _attach_image_sources(products, pages_by_cat["products"] + home, used)

    # 列表页上没有图的条目：打开它自己的详情页，取分享图或正文第一张图
    site_og = og_image(home_html, final_url)
    listing = {u.rstrip("/") for plist in pages_by_cat.values() for u, _ in plist}
    need = [it for it in projects[:6] + products[:6] if not it.get("image_src") and it["url"].rstrip("/") not in listing]
    details = await asyncio.gather(*[_fetch_page(client, it["url"]) for it in need])
    detail_pages: list[tuple[str, str, str]] = []
    for it, res in zip(need, details):
        if not res:
            continue
        d_url, d_html = res
        kind = "project" if it in projects else "product"
        detail_pages.append((kind, d_url, d_html))
        og = og_image(d_html, d_url)
        cands = ([og] if og and og != site_og else []) + [im["src"] for im in page_images(d_html, d_url)]
        src = next((c for c in cands if c not in used), "")
        if src:
            used.add(src)
            it["image_src"] = src

    # 图集：案例页、产品页、详情页上其余的实拍图；都没有时退回首页
    gallery_src: list[tuple[str, str, str, str]] = []
    def add(kind: str, pages: list[tuple[str, str]], cap: int) -> None:
        n = 0
        for u, h in pages:
            for im in page_images(h, u):
                if n >= cap:
                    return
                if im["src"] not in used:
                    used.add(im["src"])
                    gallery_src.append((kind, im["src"], im["alt"], u))
                    n += 1
    add("project", pages_by_cat["projects"] + [(u, h) for k, u, h in detail_pages if k == "project"], 12)
    add("product", pages_by_cat["products"] + [(u, h) for k, u, h in detail_pages if k == "product"], 10)
    add("home", home, 8 if len(gallery_src) < 6 else 4)

    wanted = [("c", it["image_src"]) for it in projects if it.get("image_src")]
    wanted += [("p", it["image_src"]) for it in products if it.get("image_src")]
    wanted += [("g", src) for _, src, _, _ in gallery_src]
    files = await download_thumbs(client, wanted[:MAX_PHOTOS], img_dir, final_url)
    for it in products + projects:
        it["image"] = files.get(it.get("image_src", ""), "")
    return [{"file": files[src], "kind": kind, "caption": alt, "page": page} for kind, src, alt, page in gallery_src if src in files]


async def deep_crawl_company_site(url: str, img_dir: Path | None = None) -> dict[str, Any]:
    target = (url or "").strip()
    if not target:
        return {"reachable": False, "error": "empty_url"}
    if "://" not in target:
        target = "https://" + target

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=12.0, headers=BROWSER_HEADERS) as client:
            home_res = await _fetch_page(client, target)
            if not home_res:
                return {"reachable": False, "domain": normalize_domain(target), "final_url": target, "error": "unreachable"}
            final_url, home_html = home_res
            dom = normalize_domain(final_url)
            if is_blocked_directory(dom):
                return {"reachable": False, "domain": dom, "final_url": final_url, "error": "directory_or_social"}

            m_title = re.search(r"<title[^>]*>(.*?)</title>", home_html, re.I | re.S)
            title = re.sub(r"\s+", " ", unescape(m_title.group(1))).strip()[:140] if m_title else ""
            m_desc = META_DESC_RE.search(home_html)
            meta_desc = re.sub(r"\s+", " ", unescape(m_desc.group(1))).strip()[:300] if m_desc else ""

            cat_urls = _pick_category_links(home_html, final_url, dom)
            fetch_jobs = [(cat, u) for cat, urls in cat_urls.items() for u in urls]
            fetched_list = await asyncio.gather(*[_fetch_page(client, u) for _, u in fetch_jobs])

            pages_by_cat: dict[str, list[tuple[str, str]]] = {"home": [(final_url, home_html)], "about": [], "contact": [], "products": [], "projects": []}
            all_pages: list[tuple[str, str]] = [(final_url, home_html)]
            for (cat, _), page_res in zip(fetch_jobs, fetched_list):
                if page_res:
                    pages_by_cat[cat].append(page_res)
                    all_pages.append(page_res)

            all_html = "\n".join(h for _, h in all_pages)
            all_text = "\n".join(_strip_html(h) for _, h in all_pages)
            emails, phones, whatsapps = _extract_contacts(all_html, all_text)
            socials = _extract_socials(all_html)
            products_found = _extract_page_items(pages_by_cat["products"], dom, 15)
            if not products_found:
                products_found = _extract_page_items([(final_url, home_html)], dom, 8)
            projects_found = _extract_page_items(pages_by_cat["projects"], dom, 12)

            gallery: list[dict[str, str]] = []
            if img_dir is not None:
                gallery = await _collect_photos(client, img_dir, final_url, home_html, pages_by_cat, products_found, projects_found)

        for it in products_found + projects_found:
            it.pop("pos", None)
            it.pop("image_src", None)
        section_texts = {
            cat: "\n".join(_strip_html(h) for _, h in plist)[:2200]
            for cat, plist in pages_by_cat.items()
            if plist
        }
        return {
            "reachable": True,
            "final_url": final_url,
            "domain": dom,
            "title": title,
            "meta_description": meta_desc,
            "emails": emails,
            "phones": phones,
            "whatsapp": whatsapps,
            "socials": socials,
            "products_found": products_found,
            "projects_found": projects_found,
            "gallery": gallery,
            "pdf_urls": _extract_pdf_urls(all_html, final_url),
            "section_texts": section_texts,
            "evidence_urls": [u for u, _ in all_pages],
        }
    except Exception as exc:
        return {"reachable": False, "domain": normalize_domain(target), "final_url": target, "error": str(exc)[:140]}
