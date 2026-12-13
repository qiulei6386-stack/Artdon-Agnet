"""Vision OCR extractor for single-product / inquiry screenshot quotes -> Guangzhou ERP match."""
from __future__ import annotations

import base64
import json
import re
import time
from typing import Any
import httpx
from fastapi import HTTPException
from .db import pool
from .gemini_guard import log_gemini_usage, parse_gemini_usage, post_gemini_generate, thinking_gen_config
from .gz_quote_engine import PCT_LEVEL, _extract_regex, match_and_calculate_parsed

MAX_IMG_BYTES = 10 * 1024 * 1024
ALLOWED_MIME = {"image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif"}


def _build_prompt(extra_text: str) -> str:
    note = f"\n补充说明：{extra_text.strip()}" if extra_text.strip() else ""
    return (
        "你是雅大光电(Artdon)照明报价工程师。请读取客户询价图片（产品截图、灯具参数表、聊天截图或报价单片段），"
        "提取可报价的灯具配置参数与规格字段，严格输出 JSON 对象（未知字段填 null）：\n"
        '{"customer":null,"model_code":null,"model_codes":[],"series_name":null,"fixture_type":null,"installation":null,"trim_type":null,"diameter_mm":null,'
        '"cutout_mm":null,"dimensions":null,"track_wires":null,"finish_color":"Matt Black","power_w":null,'
        '"cct":null,"cri":null,"beam":null,"voltage":null,"dimming":null,"ip":null,'
        '"led_query":null,"driver_query":null,"optic_query":null,"connector_query":null,'
        '"qty":100,"currency":"USD","level":"P3","exclude_driver":false,"notes":null,'
        '"has_product_photo":true,"photo_bbox":null,'
        '"ai_summary":"一句话总结图中识别到的产品与配置","uncertainties":["列出不清晰或需人工确认的字段"]}\n'
        "说明：\n"
        "1. series_name 请规范为英文系列（如 SPECTRUM / MOVA / ARTAX）；installation 填 recessed|track|magnetic|surface|pendant|wall；trim_type 嵌入式填 有边 或 无边。\n"
        "2. 若图中包含灯具外观照片/产品图，has_product_photo 设为 true，并尽量给 photo_bbox([x1,y1,x2,y2], 0-1000 归一化坐标，整张就是产品图则填 null)；纯文字截图设 false。\n"
        "3. led_query / driver_query 提取核心品牌或型号词（如 CREE 1820、F90 V10A、伊戈尔 15W）；不清晰处写入 uncertainties。\n"
        "4. 始终只输出单个 JSON 对象（绝不输出数组）；若图中有表格/多款产品，请将第一款填入主字段，并把图中出现的所有商品型号编码全部写入 model_codes 数组（例如 [\"LZ71003\",\"LZ71005\"]），不要遗漏型号和单价。"
        f"{note}"
    )


def _strip_fence(raw: str) -> str:
    s = str(raw or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
        s = re.sub(r"\s*```$", "", s)
    return s.strip()


def _merge_json_list(items: list[Any]) -> dict[str, Any]:
    dicts = [x for x in items if isinstance(x, dict)]
    if not dicts:
        return {}
    base = dict(dicts[0])
    codes: list[str] = []
    notes: list[str] = []
    for d in dicts:
        for c in ([d.get("model_code")] + (d.get("model_codes") if isinstance(d.get("model_codes"), list) else [])):
            s = str(c or "").strip()
            if s and s.lower() not in ("null", "none") and s not in codes:
                codes.append(s)
        n = str(d.get("notes") or d.get("ai_summary") or "").strip()
        if n and n not in notes:
            notes.append(n)
    if codes:
        base["model_codes"] = codes
        if not base.get("model_code"):
            base["model_code"] = codes[0]
    if notes:
        base["notes"] = "；".join(notes)[:300]
    return base


def _parse_json(raw: str) -> dict[str, Any]:
    txt = _strip_fence(raw)
    try:
        data = json.loads(txt)
        if isinstance(data, dict):
            return data
        if isinstance(data, list):
            return _merge_json_list(data)
        return {}
    except Exception:
        if m := re.search(r"\{[\s\S]*\}", txt):
            try:
                data = json.loads(m.group(0))
                return data if isinstance(data, dict) else {}
            except Exception:
                pass
    return {}


def _is_meaningful_vision(j: dict[str, Any]) -> bool:
    if not isinstance(j, dict) or not j:
        return False
    codes = j.get("model_codes")
    if isinstance(codes, list) and any(str(c or "").strip() for c in codes):
        return True
    for k in ("model_code", "series_name", "fixture_type", "cutout_mm", "dimensions", "notes"):
        v = str(j.get(k) or "").strip()
        if v and v.lower() not in ("null", "none"):
            return True
    try:
        if float(j.get("power_w") or 0) > 0:
            return True
    except Exception:
        pass
    summary = str(j.get("ai_summary") or "").strip()
    return len(summary) >= 6 and not summary.startswith("已识别：通用")


def _get_providers() -> dict[str, dict[str, str]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT provider, base_url, api_key, default_model FROM llm_providers WHERE provider IN ('gemini','openai')")
        rows = cur.fetchall()
    return {str(r["provider"]): dict(r) for r in rows}


async def _vision_gemini(prov: dict[str, str], b64: str, mime: str, prompt: str) -> tuple[str, dict[str, Any]]:
    base = (prov.get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    model = (prov.get("default_model") or "gemini-3.8-flash").strip()
    key = (prov.get("api_key") or "").strip()
    gc = thinking_gen_config(model, "LOW", max_output_tokens=2048, json_mode=True)
    gc["temperature"] = 0.1
    payload = {"contents": [{"parts": [{"text": prompt}, {"inlineData": {"mimeType": mime, "data": b64}}]}], "generationConfig": gc}
    t0, ok, err, tin, tout, tth = time.perf_counter(), False, "", 0, 0, 0
    try:
        async with httpx.AsyncClient(timeout=45) as c:
            r = await post_gemini_generate(c, f"{base}/models/{model}:generateContent", key, payload)
        if r.status_code != 200:
            raise RuntimeError(f"Gemini {r.status_code}: {r.text[:160]}")
        raw = r.json()
        tin, tout, tth, _ = parse_gemini_usage(raw)
        ok = True
        parts = (((raw.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
        non_thought = [str(p.get("text") or "") for p in parts if isinstance(p, dict) and not p.get("thought") and p.get("text")]
        txt = "\n".join(non_thought or [str(p.get("text") or "") for p in parts if isinstance(p, dict)])
        return model, _parse_json(txt)
    except Exception as exc:
        err = str(exc)[:220]
        raise
    finally:
        log_gemini_usage("quote_img", model, ok, int((time.perf_counter() - t0) * 1000),
                         tokens_in=tin, tokens_out=tout, thoughts_tokens=tth, grounded=False, error=err)


async def _vision_openai(prov: dict[str, str], b64: str, mime: str, prompt: str) -> tuple[str, dict[str, Any]]:
    base = (prov.get("base_url") or "https://api.openai.com/v1").rstrip("/")
    model = (prov.get("default_model") or "gpt-6.2-sol").strip()
    key = (prov.get("api_key") or "").strip()
    payload = {
        "model": model, "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]}],
    }
    async with httpx.AsyncClient(timeout=45) as c:
        r = await c.post(f"{base}/chat/completions", headers={"authorization": f"Bearer {key}"}, json=payload)
    if r.status_code != 200:
        raise RuntimeError(f"OpenAI {r.status_code}: {r.text[:160]}")
    txt = str((((r.json().get("choices") or [{}])[0].get("message") or {}).get("content")) or "")
    return model, _parse_json(txt)


async def parse_gz_quote_image(data: bytes, mime: str, extra_text: str = "") -> dict[str, Any]:
    if not data:
        raise HTTPException(status_code=400, detail="请上传非空图片文件")
    if len(data) > MAX_IMG_BYTES:
        raise HTTPException(status_code=400, detail="图片大小不能超过 10MB")
    norm_mime = (mime or "image/png").split(";")[0].strip().lower()
    if norm_mime == "image/jpg":
        norm_mime = "image/jpeg"
    if norm_mime not in ALLOWED_MIME:
        raise HTTPException(status_code=400, detail="仅支持 PNG / JPG / WebP / GIF 图片")

    b64 = base64.b64encode(data).decode("ascii")
    prompt = _build_prompt(extra_text)
    provs = _get_providers()
    used_prov, used_model, j, errs = "", "", {}, []
    fallback_res: tuple[str, str, dict[str, Any]] | None = None
    for pname, fn in (("gemini", _vision_gemini), ("openai", _vision_openai)):
        p = provs.get(pname) or {}
        if not (p.get("api_key") or "").strip():
            continue
        try:
            cand_model, cand_j = await fn(p, b64, norm_mime, prompt)
            if _is_meaningful_vision(cand_j):
                used_prov, used_model, j = pname, cand_model, cand_j
                break
            errs.append(f"{pname}:empty_json")
            if fallback_res is None:
                fallback_res = (pname, cand_model, cand_j)
        except Exception as e:
            errs.append(str(e)[:120])
    if not used_prov and fallback_res is not None:
        used_prov, used_model, j = fallback_res
    if not used_prov:
        raise HTTPException(status_code=502, detail=f"图片识图报价不可用：{' | '.join(errs) or '未配置视觉模型'}")

    parsed = _extract_regex(extra_text)
    str_keys = ("model_code", "series_name", "fixture_type", "installation", "trim_type", "diameter_mm",
                "cutout_mm", "dimensions", "track_wires", "cct", "cri", "beam", "voltage", "dimming", "ip",
                "customer", "led_query", "driver_query", "optic_query", "connector_query", "notes")
    for k in str_keys:
        val = j.get(k)
        if val is not None and str(val).strip().lower() not in ("", "null", "none"):
            parsed[k] = str(val).strip()[:160]
    raw_codes = j.get("model_codes")
    if isinstance(raw_codes, list):
        clean_codes = [str(c).strip()[:60] for c in raw_codes if str(c or "").strip() and str(c).strip().lower() not in ("null", "none")]
        if clean_codes:
            parsed["model_codes"] = list(dict.fromkeys(clean_codes))[:12]
            if not parsed.get("model_code"):
                parsed["model_code"] = parsed["model_codes"][0]
    if j.get("finish_color") in ("Matt Black", "White", "Sand Black", "Silver", "Champagne", "Dark Grey"):
        parsed["finish_color"] = j["finish_color"]
    try:
        if j.get("power_w") and float(j["power_w"]) > 0:
            parsed["power_w"] = float(j["power_w"])
    except Exception:
        pass
    try:
        if j.get("qty") and int(float(j["qty"])) > 0:
            parsed["qty"] = int(float(j["qty"]))
    except Exception:
        pass
    if j.get("currency") in ("USD", "EUR", "CNY"):
        parsed["currency"] = j["currency"]
    if j.get("level") in PCT_LEVEL:
        parsed["level"] = j["level"]
    if isinstance(j.get("exclude_driver"), bool):
        parsed["exclude_driver"] = j["exclude_driver"]

    has_photo = j.get("has_product_photo") if isinstance(j.get("has_product_photo"), bool) else True
    bbox = j.get("photo_bbox") if isinstance(j.get("photo_bbox"), list) and len(j.get("photo_bbox")) == 4 else None
    uncertainties = [str(u).strip()[:120] for u in (j.get("uncertainties") or []) if str(u).strip()][:8]
    ai_summary = str(j.get("ai_summary") or "")[:180]
    raw_txt = " ".join(filter(None, [extra_text, ai_summary, parsed.get("model_code"), *(parsed.get("model_codes") or []), parsed.get("series_name")]))
    res = await match_and_calculate_parsed(
        parsed, raw_txt, parsed_by=f"vision:{used_prov}/{used_model}+gz_erp",
        ai_summary=ai_summary, uncertainties=uncertainties, used_llm=True,
        image_bytes=data, has_product_photo=has_photo, photo_bbox=bbox,
    )
    return {**res, "provider": used_prov, "model": used_model, "photo_bbox": bbox}
