"""Guangzhou-aligned DINOv2 ONNX visual encoder & hard-condition product image search."""
from __future__ import annotations

import io
from pathlib import Path
import re
import threading
from typing import Any
import numpy as np
from PIL import Image, ImageOps
from .db import pool
from .gz_quote_store import find_bom

MODEL_PATH = Path("/data/uploads/visual_models/dinov2-small-quantized.onnx")
THUMB_DIR = Path("/data/uploads/bom_thumbs")
FEATURE_DIM = 384
_MEAN = np.asarray([0.485, 0.456, 0.406], dtype=np.float32)
_STD = np.asarray([0.229, 0.224, 0.225], dtype=np.float32)
_LOCK = threading.Lock()
_SESS: tuple[Any, str] | None = None

_INST_ALIASES = {
    "downlight": "recessed", "spotlight": "recessed", "recessed": "recessed", "嵌入": "recessed",
    "track": "track", "轨道": "track", "导轨": "track",
    "magnetic": "magnetic", "磁吸": "magnetic",
    "surface": "surface", "明装": "surface", "吸顶": "surface",
    "pendant": "pendant", "吊装": "pendant", "吊灯": "pendant",
    "wall": "wall", "壁装": "wall", "壁灯": "wall",
}


def safe_thumb_name(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(model or "").strip()) + ".jpg"


def is_visual_ready() -> bool:
    if not MODEL_PATH.is_file():
        return False
    try:
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _get_session() -> tuple[Any, str] | None:
    global _SESS
    if _SESS is not None:
        return _SESS
    if not MODEL_PATH.is_file():
        return None
    with _LOCK:
        if _SESS is not None:
            return _SESS
        try:
            import onnxruntime as ort
            ort.disable_telemetry_events()
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            opts.inter_op_num_threads = 1
            opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            opts.log_severity_level = 3
            sess = ort.InferenceSession(str(MODEL_PATH), sess_options=opts, providers=["CPUExecutionProvider"])
            names = {o.name for o in sess.get_outputs()}
            out_name = "last_hidden_state" if "last_hidden_state" in names else ("pooler_output" if "pooler_output" in names else next(iter(names)))
            _SESS = (sess, out_name)
        except Exception:
            return None
    return _SESS


def crop_bbox(image: Image.Image, bbox: list[float] | None) -> Image.Image:
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return image
    try:
        x1, y1, x2, y2 = [float(v) for v in bbox]
    except Exception:
        return image
    if x1 < 0 or y1 < 0 or x2 <= x1 or y2 <= y1 or x2 > 1000 or y2 > 1000:
        return image
    area = ((x2 - x1) * (y2 - y1)) / 1_000_000.0
    if not 0.05 <= area <= 0.85:
        return image
    w, h = image.size
    pw, ph = (x2 - x1) / 1000.0 * w * 0.04, (y2 - y1) / 1000.0 * h * 0.04
    box = (max(0, int(x1 / 1000.0 * w - pw)), max(0, int(y1 / 1000.0 * h - ph)),
           min(w, int(x2 / 1000.0 * w + pw)), min(h, int(y2 / 1000.0 * h + ph)))
    return image.crop(box) if (box[2] - box[0] >= 32 and box[3] - box[1] >= 32) else image


def preprocess_image(data: bytes, bbox: list[float] | None = None) -> np.ndarray:
    with Image.open(io.BytesIO(data)) as src:
        src.load()
        img = ImageOps.exif_transpose(src)
        if "A" in img.getbands() or "transparency" in img.info:
            rgba = img.convert("RGBA")
            white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            img = Image.alpha_composite(white, rgba).convert("RGB")
        else:
            img = img.convert("RGB")
    img = crop_bbox(img, bbox)
    w, h = img.size
    scale = 256.0 / max(1, min(w, h))
    resized = img.resize((max(224, int(w * scale)), max(224, int(h * scale))), Image.Resampling.BICUBIC)
    left, top = (resized.width - 224) // 2, (resized.height - 224) // 2
    cropped = resized.crop((left, top, left + 224, top + 224))
    arr = np.asarray(cropped, dtype=np.float32) / np.float32(255.0)
    return np.ascontiguousarray(((arr - _MEAN) / _STD).transpose(2, 0, 1)[None])


def encode_query_image(data: bytes, bbox: list[float] | None = None) -> np.ndarray | None:
    pair = _get_session()
    if not pair:
        return None
    sess, out_name = pair
    pixels = preprocess_image(data, bbox)
    raw = sess.run([out_name], {"pixel_values": pixels})[0]
    arr = np.asarray(raw, dtype=np.float32)
    vec = arr[0, 0] if arr.ndim == 3 else arr[0]
    norm = float(np.linalg.norm(vec))
    if not np.isfinite(norm) or norm < 1e-8:
        return None
    return np.ascontiguousarray(vec / np.float32(norm))


def bom_hard_facts(row: dict[str, Any]) -> tuple[str, str]:
    blob = f"{row.get('category', '')} {row.get('name', '')} {row.get('series', '')}"
    inst = ""
    if re.search(r"磁吸|magnetic", blob, re.I):
        inst = "magnetic"
    elif re.search(r"导轨|轨道|track", blob, re.I):
        inst = "track"
    elif re.search(r"嵌入|筒灯|downlight", blob, re.I):
        inst = "recessed"
    elif re.search(r"明装|吸顶|surface", blob, re.I):
        inst = "surface"
    elif re.search(r"吊装|吊灯|pendant", blob, re.I):
        inst = "pendant"
    elif re.search(r"壁装|壁灯|wall", blob, re.I):
        inst = "wall"
    trim = "无边" if re.search(r"无边|无框|trimless|frameless", blob, re.I) else ("有边" if re.search(r"有边|带边|trimmed", blob, re.I) else "")
    return inst, trim


def _req_hard_facts(parsed: dict[str, Any]) -> tuple[str, str]:
    raw_inst = str(parsed.get("installation") or parsed.get("fixture_type") or "").strip().lower()
    inst = _INST_ALIASES.get(raw_inst, "")
    raw_trim = str(parsed.get("trim_type") or "").strip()
    trim = "无边" if re.search(r"无边|无框|trimless", raw_trim, re.I) else ("有边" if re.search(r"有边|带边|trimmed", raw_trim, re.I) else "")
    return inst, trim


def visual_search_boms(
    image_bytes: bytes, parsed: dict[str, Any], *, bbox: list[float] | None = None, limit: int = 10,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, Any]]:
    q_vec = encode_query_image(image_bytes, bbox)
    if q_vec is None:
        return None, [], {"available": False}
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT v.model, v.vec, b.name, b.stage, b.category, b.series, b.dimensions, b.cutout,
                      COALESCE(NULLIF(b.image_url,''), NULLIF(v.image_url,'')) AS image_url,
                      b.drawing_url, b.notes, b.base_cost_cny
               FROM gz_bom_visual v JOIN gz_bom_models b ON b.model = v.model"""
        )
        all_rows = cur.fetchall()
    if not all_rows:
        return None, [], {"available": True, "total_indexed": 0}

    req_inst, req_trim = _req_hard_facts(parsed)
    pool_rows, desc = all_rows, "全库视觉比对"
    if req_inst:
        inst_rows = [r for r in all_rows if bom_hard_facts(r)[0] == req_inst]
        trim_rows = [r for r in inst_rows if bom_hard_facts(r)[1] == req_trim] if req_trim else []
        if len(trim_rows) >= 3:
            pool_rows, desc = trim_rows, f"硬条件 {req_inst}/{req_trim}"
        elif len(inst_rows) >= 3:
            pool_rows, desc = inst_rows, f"硬条件 {req_inst}"

    mat = np.vstack([np.frombuffer(r["vec"], dtype=np.float32) for r in pool_rows])
    sims = mat @ q_vec
    sz = re.sub(r"\D", "", str(parsed.get("cutout_mm") or parsed.get("diameter_mm") or ""))
    series = str(parsed.get("series_name") or "").strip().upper()
    scored: list[tuple[float, float, dict[str, Any]]] = []
    for idx, r in enumerate(pool_rows):
        sim = float(sims[idx])
        bonus = 0.02 if float(r.get("base_cost_cny") or 0) > 0 else 0.0
        blob = f"{r.get('dimensions', '')} {r.get('cutout', '')} {r.get('model', '')}"
        if sz and re.search(rf"\b0*{sz}\b", blob):
            bonus += 0.03
        if series and series in f"{r.get('series', '')} {r.get('name', '')}".upper():
            bonus += 0.02
        scored.append((sim + bonus, sim, r))
    scored.sort(key=lambda x: x[0], reverse=True)

    cands: list[dict[str, Any]] = []
    for _, sim, r in scored[:limit]:
        row = {k: r[k] for k in ("model", "name", "stage", "category", "series", "dimensions", "cutout", "image_url", "drawing_url", "base_cost_cny")}
        row["visual_score"] = round(max(0.0, min(1.0, sim)) * 100.0, 1)
        cands.append(row)
    top_sim = scored[0][1] if scored else 0.0
    if not cands or top_sim < 0.42:
        return None, cands, {"available": True, "pool_size": len(pool_rows), "total_indexed": len(all_rows), "top_sim": round(top_sim * 100.0, 1), "hard_filter": desc}
    best, _ = find_bom(cands[0]["model"])
    return best, cands, {"available": True, "pool_size": len(pool_rows), "total_indexed": len(all_rows), "top_sim": round(top_sim * 100.0, 1), "hard_filter": desc}
