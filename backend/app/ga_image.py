"""Product-photo background removal that keeps the subject's original pixels and size.

Only an alpha mask is computed: the background model is interpolated from the image border (handles studio gradients),
the background region is flood-filled from the border, and a soft band gives anti-aliased edges and partial alpha for
translucent shades. Enclosed light areas are kept as subject on purpose, so white nameplates, logos and diffusers are
not punched out. Checks report transparency, unchanged subject pixels, thin-cable retention and nameplate retention.
"""
import io
from typing import Any
import numpy as np
from PIL import Image

BAND = 4


def _load(raw: bytes) -> np.ndarray:
    im = Image.open(io.BytesIO(raw))
    if im.mode in ("RGBA", "LA", "P"):
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        im = bg
    return np.asarray(im.convert("RGB")).astype(np.float32)


def _bg_model(a: np.ndarray) -> np.ndarray:
    """Background colour per pixel: per-column medians of the top and bottom bands, blended vertically."""
    h = a.shape[0]
    top = _smooth(np.median(a[:BAND], axis=0))
    bot = _smooth(np.median(a[-BAND:], axis=0))
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    return top[None] * (1 - t) + bot[None] * t


def _smooth(row: np.ndarray, k: int = 41) -> np.ndarray:
    """Median across neighbouring columns, so a thin cable touching the edge does not distort the background model."""
    pad = np.pad(row, ((k // 2, k // 2), (0, 0)), mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, k, axis=0)
    return np.median(win, axis=-1)


def _dilate(m: np.ndarray) -> np.ndarray:
    out = m.copy()
    out[1:] |= m[:-1]
    out[:-1] |= m[1:]
    out[:, 1:] |= m[:, :-1]
    out[:, :-1] |= m[:, 1:]
    return out


def _flood(seed: np.ndarray, allowed: np.ndarray, limit: int = 6000) -> np.ndarray:
    cur = seed & allowed
    for _ in range(limit):
        nxt = _dilate(cur) & allowed
        if (nxt == cur).all():
            break
        cur = nxt
    return cur


def remove_background(raw: bytes, tol_low: float = 16.0, tol_high: float = 44.0) -> tuple[bytes, np.ndarray, dict[str, Any]]:
    a = _load(raw)
    h, w, _ = a.shape
    bgm = _bg_model(a)
    dist = np.sqrt(((a - bgm) ** 2).sum(axis=2))
    border = np.zeros((h, w), bool)
    border[:BAND], border[-BAND:], border[:, :BAND], border[:, -BAND:] = True, True, True, True
    cand = dist < tol_low
    bg = _flood(border & cand, cand)
    alpha = np.full((h, w), 255.0, np.float32)
    alpha[bg] = 0
    near = _dilate(_dilate(bg))
    soft = near & ~bg & (dist < tol_high)
    alpha[soft] = np.clip((dist[soft] - tol_low) / (tol_high - tol_low), 0, 1) * 255
    alpha_u8 = alpha.astype(np.uint8)
    rgba = np.dstack([a.astype(np.uint8), alpha_u8])
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG", optimize=True)
    border_std = float(np.std(a[border], axis=0).mean())
    return buf.getvalue(), alpha_u8, {"width": w, "height": h, "border_noise": round(border_std, 1), "tolerance": [tol_low, tol_high]}


def white_version(raw: bytes, alpha: np.ndarray, keep_shadow: bool = True) -> tuple[bytes, dict[str, Any]]:
    """Subject on pure white. keep_shadow re-uses the original's darker-than-background pixels as a soft shadow."""
    a = _load(raw)
    al = alpha.astype(np.float32) / 255.0
    note = "纯白底，无阴影"
    if keep_shadow:
        lum = a.mean(axis=2)
        bgl = _bg_model(a).mean(axis=2)
        shadow = np.clip((bgl - lum - 3) / 35.0, 0, 1) * 0.85
        shadow[al > 0] = 0
        al = np.maximum(al, shadow)
        note = "白底，保留原图阴影（取自原图比背景暗的像素）"
    out = a * al[..., None] + 255.0 * (1 - al[..., None])
    buf = io.BytesIO()
    Image.fromarray(out.clip(0, 255).astype(np.uint8), "RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue(), {"note": note}


def check_cutout(original: bytes, png: bytes) -> dict[str, Any]:
    """Deliverable checks for a transparent product PNG."""
    a = _load(original)
    im = Image.open(io.BytesIO(png))
    im.load()
    res: dict[str, Any] = {"opens": True, "mode": im.mode, "size_same": im.size == (a.shape[1], a.shape[0])}
    if im.mode != "RGBA":
        return {**res, "ok": False, "problems": ["不是带透明通道的 PNG"]}
    arr = np.asarray(im)
    al = arr[..., 3]
    res["transparent_pct"] = round(float((al == 0).mean()) * 100, 1)
    res["partial_pct"] = round(float(((al > 0) & (al < 255)).mean()) * 100, 1)
    kept = al > 0
    res["subject_pixels_unchanged"] = bool((arr[..., :3][kept].astype(np.int16) == a[kept].astype(np.int16)).all())
    bgm = _bg_model(a)
    dist = np.sqrt(((a - bgm) ** 2).sum(axis=2))
    lum = a.mean(axis=2)
    thin = (dist > 44) & (lum < 90)
    res["dark_detail_kept_pct"] = round(float(kept[thin].mean()) * 100, 1) if thin.any() else None
    ys, xs = np.where(al == 255)
    if len(ys):
        y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
        inner = np.zeros_like(kept)
        inner[y0:y1 + 1, x0:x1 + 1] = True
        bright = inner & (lum > 200) & _enclosed(al == 255)
        res["enclosed_light_kept_pct"] = round(float(kept[bright].mean()) * 100, 1) if bright.any() else None
    problems = []
    if not res["size_same"]:
        problems.append("尺寸与原图不一致")
    if res["transparent_pct"] < 3:
        problems.append("几乎没有透明区域：背景可能没有去掉")
    if res["transparent_pct"] > 97:
        problems.append("几乎全透明：主体可能被误删")
    if not res["subject_pixels_unchanged"]:
        problems.append("主体像素被改动")
    if res["dark_detail_kept_pct"] is not None and res["dark_detail_kept_pct"] < 95:
        problems.append(f"细线 / 吊线只保留了 {res['dark_detail_kept_pct']}%")
    res["problems"], res["ok"] = problems, not problems
    return res


def _enclosed(opaque: np.ndarray) -> np.ndarray:
    """Pixels inside the subject's horizontal span on their row (rough 'inside the lamp body' test)."""
    out = np.zeros_like(opaque)
    for y in range(opaque.shape[0]):
        xs = np.where(opaque[y])[0]
        if len(xs) > 1:
            out[y, xs.min():xs.max() + 1] = True
    return out


def alpha_of(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))[..., 3]


def check_ai_cutout(png: bytes) -> dict[str, Any]:
    im = Image.open(io.BytesIO(png))
    im.load()
    res: dict[str, Any] = {"opens": True, "mode": im.mode, "width": im.width, "height": im.height, "ai_cutout": True}
    if im.mode != "RGBA":
        return {**res, "ok": False, "problems": ["不是带透明通道的 PNG"]}
    al = np.asarray(im)[..., 3]
    res["transparent_pct"] = round(float((al <= 12).mean()) * 100, 1)
    res["partial_pct"] = round(float(((al > 12) & (al < 250)).mean()) * 100, 1)
    problems = []
    if res["transparent_pct"] < 3:
        problems.append("几乎没有透明区域：背景可能没有去掉")
    if res["transparent_pct"] > 97:
        problems.append("几乎全透明：主体可能被误删")
    res["problems"], res["ok"] = problems, not problems
    return res


def rgba_to_white(png: bytes) -> tuple[bytes, dict[str, Any]]:
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    out = Image.alpha_composite(bg, im).convert("RGB")
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue(), {"note": "纯白底（由 AI 透明 PNG 合成）"}
