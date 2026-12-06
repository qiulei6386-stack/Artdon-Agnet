"""Collect real product / project photos from a company website and store them as JPEG thumbnails for the dossier."""
import asyncio
import hashlib
from html import unescape
from io import BytesIO
from pathlib import Path
import re
import shutil
from typing import Any
from urllib.parse import urljoin, urlparse
import httpx
from PIL import Image

IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.I | re.S)
ATTR_RE = re.compile(r'([a-zA-Z_:][-\w:.]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', re.S)
BG_RE = re.compile(r"background(?:-image)?\s*:\s*[^;\"']*url\(\s*(?:&quot;|[\"'])?([^)\"'&]+)", re.I)
ANCHOR_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.I | re.S)
OG_RE = re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']', re.I)
HEAD_RE = re.compile(r"<h[1-4]\b[^>]*>(.*?)</h[1-4]>", re.I | re.S)
TAG_RE = re.compile(r"<[^>]+>")
# 不是内容图的图片：标志、图标、占位图、社交按钮、统计像素等
JUNK_RE = re.compile(
    r"logo|icon|sprite|favicon|avatar|placeholder|blank\.|loading|loader|spinner|flag|payment|badge|whatsapp|facebook|"
    r"instagram|linkedin|youtube|zalo|pixel|1x1|emoji|arrow|button|btn[-_.]|captcha|gravatar|data:image",
    re.I,
)
BAD_EXT_RE = re.compile(r"\.(?:svg|gif|ico)(?:$|\?)", re.I)
SRC_ATTRS = ("data-src", "data-lazy-src", "data-original", "data-lazy", "data-image", "data-bg", "src")
THUMB_MAX = 760
MAX_BYTES = 8_000_000


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", unescape(TAG_RE.sub(" ", html or ""))).strip()


def _from_srcset(val: str) -> str:
    """Pick the widest candidate from a srcset attribute."""
    best, best_w = "", -1.0
    for part in (val or "").split(","):
        bits = part.strip().split()
        if not bits:
            continue
        w = 0.0
        if len(bits) > 1:
            m = re.match(r"([\d.]+)[wx]", bits[1])
            w = float(m.group(1)) if m else 0.0
        if w > best_w:
            best, best_w = bits[0], w
    return best


def _img_src(tag: str, page_url: str) -> tuple[str, str]:
    attrs = {k.lower(): unescape(a or b or "").strip() for k, a, b in ATTR_RE.findall(tag)}
    for dim in ("width", "height"):
        v = attrs.get(dim, "")
        if v.isdigit() and int(v) < 120:
            return "", ""
    src = _from_srcset(attrs.get("data-srcset") or attrs.get("srcset") or "")
    if not src or src.startswith("data:"):
        src = next((attrs[a] for a in SRC_ATTRS if attrs.get(a) and not attrs[a].startswith("data:")), "")
    return _clean(src, page_url), (attrs.get("alt") or attrs.get("title") or "")[:120]


def _clean(src: str, page_url: str) -> str:
    src = (src or "").strip()
    if not src or src.startswith("data:"):
        return ""
    full = urljoin(page_url, src)
    if not full.startswith(("http://", "https://")) or BAD_EXT_RE.search(full):
        return ""
    name = urlparse(full).path.rsplit("/", 1)[-1]
    return "" if JUNK_RE.search(name) or JUNK_RE.search(urlparse(full).path[-60:]) else full


def page_images(html: str, page_url: str) -> list[dict[str, Any]]:
    """Every content-looking image on a page, in document order, with its position."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for m in IMG_TAG_RE.finditer(html):
        src, alt = _img_src(m.group(0), page_url)
        if src and src not in seen:
            seen.add(src)
            out.append({"src": src, "alt": alt, "pos": m.start()})
    for m in BG_RE.finditer(html):
        src = _clean(unescape(m.group(1)), page_url)
        if src and src not in seen:
            seen.add(src)
            out.append({"src": src, "alt": "", "pos": m.start()})
    out.sort(key=lambda x: x["pos"])
    return out


def link_images(html: str, page_url: str) -> dict[str, str]:
    """Map link target -> image shown inside that link (the usual product / project card)."""
    out: dict[str, str] = {}
    for m in ANCHOR_RE.finditer(html):
        href = re.search(r'href=["\']([^"\'#]+)["\']', m.group(1), re.I)
        if not href:
            continue
        full = urljoin(page_url, unescape(href.group(1)).strip()).split("#")[0].rstrip("/")
        if full in out:
            continue
        block = m.group(0)
        tag = IMG_TAG_RE.search(block)
        src = _img_src(tag.group(0), page_url)[0] if tag else ""
        if not src:
            bg = BG_RE.search(block)
            src = _clean(unescape(bg.group(1)), page_url) if bg else ""
        if src:
            out[full] = src
    return out


def nearest_image(imgs: list[dict[str, Any]], pos: int, used: set[str], reach: int = 3000) -> str:
    best, best_d = "", reach
    for im in imgs:
        d = abs(im["pos"] - pos)
        if d < best_d and im["src"] not in used:
            best, best_d = im["src"], d
    return best


def og_image(html: str, page_url: str) -> str:
    m = OG_RE.search(html)
    return _clean(unescape(m.group(1)), page_url) if m else ""


def heading_positions(html: str) -> list[tuple[str, int]]:
    return [(_text(m.group(1)), m.start()) for m in HEAD_RE.finditer(html)]


def _to_thumb(raw: bytes) -> bytes | None:
    """Validate that the bytes are a real photo of useful size and return a JPEG thumbnail."""
    try:
        im = Image.open(BytesIO(raw))
        im.load()
    except Exception:
        return None
    w, h = im.size
    if w < 240 or h < 160 or not (0.38 <= w / h <= 3.4):
        return None
    if im.mode in ("RGBA", "LA", "P"):
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    im.thumbnail((THUMB_MAX, THUMB_MAX))
    # 几乎纯色的图（占位块、分隔条）没有判断价值
    if len(im.resize((16, 16)).getcolors(256) or []) <= 3:
        return None
    buf = BytesIO()
    im.save(buf, "JPEG", quality=80, optimize=True)
    return buf.getvalue()


async def download_thumbs(client: httpx.AsyncClient, wanted: list[tuple[str, str]], out_dir: Path, referer: str) -> dict[str, str]:
    """Download (prefix, src) pairs, keep the usable ones as <prefix><n>.jpg and return src -> file name."""
    if out_dir.exists():
        shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(6)

    async def fetch(src: str) -> bytes | None:
        async with sem:
            try:
                r = await client.get(src, headers={"Referer": referer, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"}, timeout=10.0)
                if r.status_code >= 400 or len(r.content) < 5000 or len(r.content) > MAX_BYTES:
                    return None
                return _to_thumb(r.content)
            except Exception:
                return None

    uniq = list(dict.fromkeys(src for _, src in wanted))
    thumbs = dict(zip(uniq, await asyncio.gather(*[fetch(s) for s in uniq])))
    files: dict[str, str] = {}
    hashes: set[str] = set()
    counters: dict[str, int] = {}
    for prefix, src in wanted:
        data = thumbs.get(src)
        if not data or src in files:
            continue
        digest = hashlib.sha1(data).hexdigest()
        if digest in hashes:
            continue
        hashes.add(digest)
        n = counters.get(prefix, 0)
        counters[prefix] = n + 1
        name = f"{prefix}{n}.jpg"
        (out_dir / name).write_bytes(data)
        files[src] = name
    return files
