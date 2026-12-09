"""Vision OCR extractor + CRM pre-check for target customer list images."""
import base64
import json
import re
import time
from typing import Any
import httpx
from fastapi import HTTPException
from .db import pool
from .disc_target import _find_local_lead
from .gemini_guard import log_gemini_usage, parse_gemini_usage, post_gemini_generate, thinking_gen_config
from .gz_crm_index import clean_crm_domain, match_gz_customer, norm_company_name

MAX_IMG_BYTES = 10 * 1024 * 1024
ALLOWED_MIME = {"image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif"}


def _build_prompt(hint_country: str) -> str:
    hint = f"（当前预设参考国家：{hint_country}，仅当图片本身未写国家时可留空，不要胡乱猜测）" if hint_country else ""
    return (
        "你是外贸客户名单图像识别助手。请仔细读取图片中的所有公司/客户信息"
        f"{hint}，严格输出 JSON 对象，格式如下：\n"
        '{"items":[{"name":"公司全称","country":"英文国家名如Vietnam或空字符串",'
        '"city":"城市或空字符串","website":"官网域名如example.com或空字符串",'
        '"email":"邮箱或空字符串","phone":"电话或空字符串"}]}\n'
        "要求：\n"
        "1. 提取所有可见公司行（最多 30 家），保留公司原名（英文/越南文/中文原样），不要编造图片里没有的公司。\n"
        "2. 忽略表头、序号、页码、合计、按钮等无关文字；未知字段一律填空字符串 \"\"。\n"
        "3. website 尽量提炼为纯域名或网址，仅返回合法 JSON，不要多余解释。"
    )


def _strip_fence(raw: str) -> str:
    s = str(raw or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
        s = re.sub(r"\s*```$", "", s)
    return s.strip()


def _parse_items(raw: str) -> list[dict[str, str]]:
    txt = _strip_fence(raw)
    data: Any = None
    for candidate in (txt,):
        try:
            data = json.loads(candidate)
            break
        except Exception:
            m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", candidate)
            if m:
                try:
                    data = json.loads(m.group(1))
                    break
                except Exception:
                    pass
    rows = data.get("items") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    if not isinstance(rows, list):
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = re.sub(r"\s+", " ", str(row.get("name") or "")).strip()[:160]
        if not name or len(name) < 2:
            continue
        key = norm_company_name(name) or name.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "name": name,
            "country": str(row.get("country") or "").strip()[:80],
            "city": str(row.get("city") or "").strip()[:80],
            "website": clean_crm_domain(str(row.get("website") or "")) or str(row.get("website") or "").strip()[:160],
            "email": str(row.get("email") or "").strip()[:120],
            "phone": str(row.get("phone") or "").strip()[:60],
        })
        if len(out) >= 30:
            break
    return out


def _get_providers() -> dict[str, dict[str, str]]:
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT provider, base_url, api_key, default_model FROM llm_providers WHERE provider IN ('gemini','openai')"
        )
        rows = cur.fetchall()
    return {str(r["provider"]): dict(r) for r in rows}


async def _extract_via_gemini(prov: dict[str, str], b64: str, mime: str, prompt: str) -> tuple[str, list[dict[str, str]]]:
    base = (prov.get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    model = (prov.get("default_model") or "gemini-3.8-flash").strip()
    key = (prov.get("api_key") or "").strip()
    url = f"{base}/models/{model}:generateContent"
    gc = thinking_gen_config(model, "MINIMAL", max_output_tokens=1500, json_mode=True)
    gc["temperature"] = 0.1
    payload = {"contents": [{"parts": [{"text": prompt}, {"inlineData": {"mimeType": mime, "data": b64}}]}], "generationConfig": gc}
    t0, ok, err, tin, tout, tth = time.perf_counter(), False, "", 0, 0, 0
    try:
        async with httpx.AsyncClient(timeout=45) as c:
            r = await post_gemini_generate(c, url, key, payload)
        if r.status_code != 200:
            raise RuntimeError(f"Gemini {r.status_code}: {r.text[:160]}")
        raw = r.json()
        tin, tout, tth, _ = parse_gemini_usage(raw)
        ok = True
        parts = (((raw.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
        txt = "\n".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))
        return model, _parse_items(txt)
    except Exception as exc:
        err = str(exc)[:220]
        raise
    finally:
        log_gemini_usage("target_img", model, ok, int((time.perf_counter() - t0) * 1000),
                         tokens_in=tin, tokens_out=tout, thoughts_tokens=tth, grounded=False, error=err)


async def _extract_via_openai(prov: dict[str, str], b64: str, mime: str, prompt: str) -> tuple[str, list[dict[str, str]]]:
    base = (prov.get("base_url") or "https://api.openai.com/v1").rstrip("/")
    model = (prov.get("default_model") or "gpt-6.2-sol").strip()
    key = (prov.get("api_key") or "").strip()
    payload = {
        "model": model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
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
    return model, _parse_items(txt)


def _precheck_items(items: list[dict[str, str]]) -> dict[str, Any]:
    enriched: list[dict[str, Any]] = []
    cnt = {"total": len(items), "gz_existing": 0, "lead_existing": 0, "new": 0}
    with pool.connection() as conn, conn.cursor() as cur:
        for it in items:
            dom = clean_crm_domain(it.get("website") or "")
            emails = [it["email"]] if it.get("email") else None
            phones = [it["phone"]] if it.get("phone") else None
            gz = match_gz_customer(cur, domain=dom, name=it["name"], emails=emails, phones=phones)
            lead = None if gz else _find_local_lead(cur, dom, it["name"])
            status = "gz_existing" if gz else ("lead_existing" if lead else "new")
            cnt[status] += 1
            enriched.append({
                **it,
                "domain": dom,
                "pre_status": status,
                "gz_crm": gz,
                "lead_id": int(lead["id"]) if lead else None,
            })
    return {"items": enriched, "summary": cnt}


async def extract_companies_from_image(data: bytes, mime: str, hint_country: str = "") -> dict[str, Any]:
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
    prompt = _build_prompt(hint_country.strip())
    provs = _get_providers()
    used_prov, used_model, items, errs = "", "", [], []
    for pname, fn in (("gemini", _extract_via_gemini), ("openai", _extract_via_openai)):
        p = provs.get(pname) or {}
        if not (p.get("api_key") or "").strip():
            continue
        try:
            used_model, items = await fn(p, b64, norm_mime, prompt)
            used_prov = pname
            break
        except Exception as e:
            errs.append(str(e)[:120])
    if not used_prov:
        raise HTTPException(status_code=502, detail=f"图片识别不可用：{' | '.join(errs) or '未配置视觉模型'}")
    checked = _precheck_items(items)
    return {"ok": True, "provider": used_prov, "model": used_model, "count": len(checked["items"]), **checked}
