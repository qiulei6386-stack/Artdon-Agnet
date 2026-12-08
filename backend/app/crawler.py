"""Async company website crawler extracting only verified HTML contacts and text."""
from html import unescape
import re
from typing import Any
from urllib.parse import urljoin, urlparse
import httpx

BLOCKED_EXACT = {
    "facebook.com", "linkedin.com", "instagram.com", "youtube.com", "youtu.be", "tiktok.com",
    "twitter.com", "x.com", "pinterest.com", "reddit.com", "wikipedia.org",
    "alibaba.com", "made-in-china.com", "globalsources.com", "google.com",
    "tokopedia.com", "tiki.vn", "trustpilot.com", "kompass.com", "dnb.com",
    "zoominfo.com", "vertexaisearch.cloud.google.com",
    "discord.com", "discord.gg", "t.me", "telegram.me", "telegram.org",
    "wa.me", "whatsapp.com", "line.me", "zalo.me", "linktr.ee", "linktree.com",
    "beacons.ai", "bit.ly", "tinyurl.com", "goo.gl", "twitch.tv", "patreon.com",
    "ko-fi.com", "github.com", "medium.com", "blogspot.com", "wordpress.com",
    "taobao.com", "1688.com", "aliexpress.com", "bukalapak.com", "blibli.com",
    "qoo10.sg", "carousell.com", "carousell.sg", "carousell.com.my",
    "mudah.my", "lelong.com.my", "sendo.vn", "kaidee.com", "pantip.com",
}
BLOCKED_PREFIXES = ("amazon.", "shopee.", "lazada.", "yelp.", "yellowpages.", "tripadvisor.")
JUNK_EMAIL_RE = re.compile(r"\.(?:png|jpe?g|gif|svg|webp|css|js)$|example\.com|sentry|wixpress|noreply|no-reply", re.I)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,10}\b")
TEL_HREF_RE = re.compile(r'href=["\']tel:([^"\']+)["\']', re.I)
PHONE_RE = re.compile(r"(?:\+\d{1,3}[\s\-.]?|\(\+?\d{1,4}\)[\s\-.]?)(?:\d[\d\s\-.()]{6,16}\d)")
WA_RE = re.compile(r"(?:wa\.me/|api\.whatsapp\.com/send\?[^\"'\s>]*phone=)(\+?\d{7,16})", re.I)
LINK_RE = re.compile(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.I | re.S)
CONTACT_HINT_RE = re.compile(r"contact|about|lien-he|lien_he|gioi-thieu|hubungi|tentang|ติดต่อ|เกี่ยวกับ", re.I)
UA = "Mozilla/5.0 (compatible; SoulightingResearchBot/1.0; +https://raxlio.com)"


def normalize_domain(url_or_dom: str) -> str:
    raw = (url_or_dom or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    host = (urlparse(raw).hostname or "").lower().strip(".")
    return host[4:] if host.startswith("www.") else host


def is_blocked_directory(domain: str) -> bool:
    d = normalize_domain(domain)
    if not d:
        return True
    if any(d == b or d.endswith("." + b) for b in BLOCKED_EXACT):
        return True
    return any(d.startswith(p) or ("." + p) in d for p in BLOCKED_PREFIXES)


def page_text(html: str) -> str:
    """Readable body text of one page: no head / nav, and headings or paragraphs end with a sentence break."""
    body = re.sub(r"<(head|nav)\b.*?</\1>", " ", html, flags=re.I | re.S)
    body = re.sub(r"</(h[1-6]|p|li|tr|div)>", ". ", body, flags=re.I)
    return re.sub(r"(\.\s*){2,}", ". ", _strip_html(body)).strip(" .")


def _strip_html(html: str) -> str:
    cleaned = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html, flags=re.I | re.S)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", unescape(cleaned)).strip()


def _extract_contacts(html: str, text: str) -> tuple[list[str], list[str], list[str]]:
    emails: list[str] = []
    for e in EMAIL_RE.findall(html + " " + text):
        el = e.lower()
        if not JUNK_EMAIL_RE.search(el) and el not in emails:
            emails.append(el)

    phones: list[str] = []
    for raw in TEL_HREF_RE.findall(html) + PHONE_RE.findall(text):
        val = re.sub(r"\s+", " ", unescape(raw)).strip()
        digits = re.sub(r"\D", "", val)
        if 8 <= len(digits) <= 15 and val not in phones:
            phones.append(val)

    whatsapps: list[str] = []
    for w in WA_RE.findall(html):
        num = "+" + re.sub(r"\D", "", w)
        if len(num) >= 8 and num not in whatsapps:
            whatsapps.append(num)
    return emails[:5], phones[:5], whatsapps[:3]


async def _fetch_html(client: httpx.AsyncClient, url: str) -> tuple[str, str]:
    resp = await client.get(url)
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}")
    ctype = (resp.headers.get("content-type") or "").lower()
    if ctype and "html" not in ctype and "text" not in ctype:
        raise RuntimeError(f"Unsupported content-type: {ctype}")
    return str(resp.url), resp.text[:400_000]


SOCIAL_LINK_RE = re.compile(r'href=["\'](https?://(?:[a-z0-9-]+\.)?(?:linkedin\.com|youtube\.com|youtu\.be|facebook\.com|instagram\.com)/[^"\'#\s]+)', re.I)


async def crawl_company_site(url: str, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    target = url.strip()
    if not target:
        return {"reachable": False, "error": "empty_url"}
    if "://" not in target:
        target = "https://" + target

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=12.0, headers={"User-Agent": UA}, transport=transport) as client:
            final_url, home_html = await _fetch_html(client, target)
            dom = normalize_domain(final_url)
            if is_blocked_directory(dom):
                return {"reachable": False, "domain": dom, "final_url": final_url, "error": "directory_or_social"}

            m_title = re.search(r"<title[^>]*>(.*?)</title>", home_html, re.I | re.S)
            title = re.sub(r"\s+", " ", unescape(m_title.group(1))).strip()[:140] if m_title else ""
            pages = [(final_url, home_html)]

            sub_urls: list[str] = []
            for href, anchor in LINK_RE.findall(home_html):
                if CONTACT_HINT_RE.search(href) or CONTACT_HINT_RE.search(anchor):
                    full = urljoin(final_url, href.strip())
                    if normalize_domain(full) == dom and full not in sub_urls and full != final_url:
                        sub_urls.append(full)
                    if len(sub_urls) >= 2:
                        break
            for sub in sub_urls:
                try:
                    s_url, s_html = await _fetch_html(client, sub)
                    pages.append((s_url, s_html))
                except Exception:
                    pass

        all_html = "\n".join(h for _, h in pages)
        all_text = "\n".join(_strip_html(h) for _, h in pages)
        emails, phones, whatsapps = _extract_contacts(all_html, all_text)
        return {
            "reachable": True,
            "final_url": final_url,
            "domain": dom,
            "title": title,
            "emails": emails,
            "phones": phones,
            "whatsapp": whatsapps,
            "evidence_urls": [u for u, _ in pages],
            "pages": [{"url": u, "title": (re.search(r"<title[^>]*>(.*?)</title>", h, re.I | re.S) or [None, ""])[1].strip()[:200],
                       "text": page_text(h)[:5000],
                       "published": (re.search(r"article:published_time['\"]\s+content=['\"]([^'\"]+)", h) or [None, ""])[1][:10]} for u, h in pages],
            "socials": list(dict.fromkeys(unescape(u).split("?")[0].rstrip("/") for u in SOCIAL_LINK_RE.findall(all_html)))[:12],
            "text_snippet": all_text[:2800],
        }
    except Exception as exc:
        return {"reachable": False, "domain": normalize_domain(target), "final_url": target, "error": str(exc)[:140]}
