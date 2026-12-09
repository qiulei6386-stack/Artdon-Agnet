"""Multi-source content planner for PPT Agent (prompt + Word/PDF/Excel + images + lead dossier -> structured slide JSON)."""
import json
import re
import time
from pathlib import Path
from typing import Any
import httpx
from . import ga_files as F
from .config import settings
from .db import pool
from .gemini_guard import parse_gemini_usage, post_gemini_generate, thinking_gen_config

VALID_LAYOUTS = ("cover", "agenda", "bullets", "split_image", "gallery", "table", "metrics", "closing")

SYS_PROMPT = """你是 Artdon Lighting（商业照明工程与灯具制造）资深演示策划总监。
根据用户提供的文字、文档（Word/PDF/Excel/TXT）、图片清单与可选客户背调资料，策划一份逻辑严密、可直接演示的 16:9 专业 PPT 大纲 JSON。
严格要求：
1. 只能输出合法 JSON，不要包含 Markdown 代码块之外的多余解释。
2. 禁止编造任何原文中不存在的型号、功率、色温、CRI、报价金额或案例数据。
3. 图片必须通过 `images` 数组引用已提供的图片编号 idx（例如 `[1, 2]`），不要虚构图片 URL。
4. layout 仅限：cover, agenda, bullets, split_image, gallery, table, metrics, closing。第 1 页固定为 cover，最后 1 页固定为 closing。
5. 每页要点控制在 3-5 条、精炼有力（每条不超过 28 个中文字或 18 个英文词），表格最多 5 列 6 行。
JSON 结构：
{
  "deck_title": "主标题",
  "subtitle": "副标题",
  "slides": [
    {
      "layout": "cover|agenda|bullets|split_image|gallery|table|metrics|closing",
      "title": "本页标题",
      "subtitle": "小标题或结论句",
      "bullets": ["要点1", "要点2"],
      "table": {"headers": ["列1","列2"], "rows": [["值1","值2"]]},
      "metrics": [{"label": "指标名", "value": "数值", "note": "简注"}],
      "images": [1],
      "notes": "演讲者备注"
    }
  ]
}"""


def gather_sources(owner: str, prompt: str, file_ids: list[int], lead_id: int | None, include_lead_images: bool) -> tuple[str, list[dict[str, Any]]]:
    """Read uploaded docs/images and optional lead dossier + matched catalog specs."""
    sections: list[str] = []
    images: list[dict[str, Any]] = []
    if prompt.strip():
        sections.append(f"【用户要求】\n{prompt.strip()}")
    doc_chars = 0
    for fid in file_ids:
        row = F.get(owner, int(fid))
        parsed = F.read_document(row)
        if parsed["type"] == "image":
            im = parsed.get("image") or {}
            images.append({"idx": len(images) + 1, "name": row["name"], "path": row["path"], "source": "upload",
                           "width": im.get("width", 0), "height": im.get("height", 0)})
        else:
            txt = "\n".join(f"[{p['ref']}] {p['text']}" for p in parsed.get("parts", []) if p.get("text"))
            if txt and doc_chars < 14000:
                take = txt[:14000 - doc_chars]
                doc_chars += len(take)
                sections.append(f"【上传文档：{row['name']}】\n{take}")
            for w in parsed.get("warnings", []):
                sections.append(f"[文档提示] {w}")
    if lead_id:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, name, country, domain, email, phone, ai_note, research_json FROM crm_leads WHERE id=%s", (int(lead_id),))
                lead = cur.fetchone()
                cur.execute("SELECT name, slug, category, headline, url FROM product_catalog LIMIT 12")
                cat = cur.fetchall()
        if lead:
            rj = lead.get("research_json") or {}
            brief = {"name": lead["name"], "country": lead["country"], "domain": lead["domain"],
                     "fit_score": rj.get("fit_score"), "summary": rj.get("executive_summary") or lead.get("ai_note"),
                     "profile": rj.get("company_profile"), "opportunity": rj.get("artdon_opportunity"),
                     "website_products": (rj.get("website_products") or [])[:5], "project_cases": (rj.get("project_cases") or [])[:5]}
            sections.append("【客户深度背调资料】\n" + json.dumps(brief, ensure_ascii=False)[:4500])
            if cat:
                sections.append("【Artdon 官网产品参考】\n" + "\n".join(f"- {c['name']} ({c['category'] or ''})" for c in cat))
            if include_lead_images:
                img_dir = Path(settings.pdf_dir) / "dossier_img" / f"lead_{lead['id']}"
                seen: set[str] = set()
                for item in (rj.get("project_cases") or []) + (rj.get("website_products") or []):
                    fn = str(item.get("image") or "")
                    if fn and fn not in seen and (img_dir / fn).is_file() and len(images) < 10:
                        seen.add(fn)
                        images.append({"idx": len(images) + 1, "name": str(item.get("name") or fn), "path": str(img_dir / fn), "source": "lead_research"})
                for g in (rj.get("gallery") or []):
                    fn = str(g.get("file") or "")
                    if fn and fn not in seen and (img_dir / fn).is_file() and len(images) < 10:
                        seen.add(fn)
                        images.append({"idx": len(images) + 1, "name": f"客户官网实拍 {fn}", "path": str(img_dir / fn), "source": "lead_research"})
    if images:
        sections.append("【可用图片清单（请在 slides[].images 里填编号 idx）】\n" + "\n".join(f"- idx={i['idx']}: {i['name']} ({i['source']})" for i in images))
    return "\n\n".join(sections), images


def _pick_provider(preferred: str) -> tuple[dict[str, Any] | None, str]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT provider, display_name, base_url, api_key, default_model FROM llm_providers")
            rows = {r["provider"]: r for r in cur.fetchall()}
    order = [preferred] if preferred in ("gemini", "openai", "claude", "compat") else ["gemini", "openai", "compat"]
    if preferred in ("gemini", "openai"):
        order.extend([p for p in ("gemini", "openai") if p != preferred])
    for p in order:
        r = rows.get(p)
        if r and r.get("api_key") and r.get("base_url") and r.get("default_model"):
            return r, p
    return None, ""


def _parse_json_obj(text: str) -> dict[str, Any]:
    s = (text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.I | re.S).strip()
    m = re.search(r"\{.*\}", s, flags=re.S)
    return json.loads(m.group(0) if m else s)


def _fallback_outline(prompt: str, context: str, images: list[dict[str, Any]], language: str, slide_count: int) -> dict[str, Any]:
    lines = [ln.strip("•- \t") for ln in (prompt or context).splitlines() if ln.strip() and not ln.startswith("【")]
    title = (lines[0][:36] if lines else "") or ("Artdon Lighting Proposal" if language == "en" else "Artdon 照明项目定制方案")
    slides: list[dict[str, Any]] = [
        {"layout": "cover", "title": title, "subtitle": "Artdon Lighting · AI 方案工坊生成（离线结构模式）",
         "images": [images[0]["idx"]] if images else [], "notes": "由本地规则基于上传素材整理生成；配置 Gemini/GPT 密钥后可全自动深度策划"},
        {"layout": "agenda", "title": "汇报议程" if language != "en" else "Agenda", "subtitle": "方案核心模块总览",
         "bullets": ["项目背景与需求摘要", "核心亮点与技术说明", "产品实拍与案例展示", "合作推进与联系方式"]},
    ]
    chunks = [lines[i:i + 4] for i in range(1, min(len(lines), 13), 4)] or [["请结合上传的文档与图片补充核心卖点", "支持下载 .pptx 后在 PowerPoint / Keynote 直接编辑"]]
    for ci, ch in enumerate(chunks):
        has_img = ci < len(images)
        slides.append({"layout": "split_image" if has_img else "bullets", "title": f"方案重点 {ci + 1}",
                       "subtitle": ch[0][:40], "bullets": ch, "images": [images[ci]["idx"]] if has_img else []})
    if len(images) >= 2:
        slides.append({"layout": "gallery", "title": "素材图片总览" if language != "en" else "Visual Showcase",
                       "subtitle": f"共嵌入 {len(images[:4])} 张高清素材图片", "images": [i["idx"] for i in images[:4]]})
    slides.append({"layout": "closing", "title": "感谢聆听 · Thank You", "subtitle": "Artdon Lighting · https://artdonlighting.com · sales@artdonlighting.com",
                   "bullets": ["本文件为真实可编辑 .pptx，可在本地自由微调文字、版式与图片"]})
    if slide_count >= 4:
        slides = slides[:1] + slides[1:slide_count - 1] + slides[-1:]
    return {"deck_title": title, "subtitle": "Artdon AI PPT Agent", "slides": slides, "fallback": True}


def _normalize_outline(raw: dict[str, Any], images: list[dict[str, Any]]) -> dict[str, Any]:
    valid_idx = {i["idx"] for i in images}
    slides = []
    for s in (raw.get("slides") or [])[:20]:
        ly = s.get("layout") if s.get("layout") in VALID_LAYOUTS else "bullets"
        imgs = [int(x) for x in (s.get("images") or []) if str(x).isdigit() and int(x) in valid_idx]
        slides.append({
            "layout": ly, "title": str(s.get("title") or "未命名页面")[:90],
            "subtitle": str(s.get("subtitle") or "")[:140],
            "bullets": [str(b)[:180] for b in (s.get("bullets") or [])[:6]],
            "table": s.get("table") if isinstance(s.get("table"), dict) else None,
            "metrics": s.get("metrics") if isinstance(s.get("metrics"), list) else [],
            "images": imgs[:4], "notes": str(s.get("notes") or "")[:500],
        })
    if not slides:
        raise ValueError("模型未返回有效页面结构")
    return {"deck_title": str(raw.get("deck_title") or slides[0]["title"])[:90],
            "subtitle": str(raw.get("subtitle") or "")[:140], "slides": slides}


async def plan_ppt(owner: str, prompt: str, file_ids: list[int], lead_id: int | None, include_lead_images: bool,
                   provider_pref: str = "auto", language: str = "zh", slide_count: int = 0) -> dict[str, Any]:
    """Build multi-source context, call Gemini or GPT for slide JSON, and fall back safely if unconfigured."""
    context, images = gather_sources(owner, prompt, file_ids, lead_id, include_lead_images)
    if not context.strip():
        raise ValueError("请至少填写一段文字、上传文件/图片，或勾选一位客户")
    prov, pkey = _pick_provider(provider_pref)
    if not prov:
        out = _fallback_outline(prompt, context, images, language, slide_count)
        return {"outline": out, "images": images, "provider": "local", "model": "template-fallback", "fallback_reason": "未配置 Gemini / OpenAI API Key"}
    lang_note = {"zh": "简体中文", "en": "Professional English", "bilingual": "中英双语对照（标题/要点清晰呈现双语）"}.get(language, "简体中文")
    cnt_note = f"严格控制在 {slide_count} 页左右" if slide_count > 0 else "按内容体量自动规划 6–10 页"
    user_msg = f"输出语言：{lang_note}\n目标页数：{cnt_note}\n\n{context}"
    t0 = time.perf_counter()
    tin = tout = tth = 0
    model = prov["default_model"]
    base = prov["base_url"].rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=75.0) as client:
            if pkey == "gemini":
                body = {
                    "systemInstruction": {"parts": [{"text": SYS_PROMPT}]},
                    "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
                    "generationConfig": thinking_gen_config(model, "LOW", max_output_tokens=4096, json_mode=True),
                }
                r = await post_gemini_generate(client, f"{base}/models/{model}:generateContent", prov["api_key"], body)
                r.raise_for_status()
                j = r.json()
                txt = "".join(p.get("text", "") for p in (((j.get("candidates") or [{}])[0]).get("content") or {}).get("parts") or [])
                tin, tout, tth, _ = parse_gemini_usage(j)
            else:
                r = await client.post(
                    f"{base}/chat/completions",
                    headers={"authorization": f"Bearer {prov['api_key']}", "content-type": "application/json"},
                    json={"model": model, "response_format": {"type": "json_object"},
                          "messages": [{"role": "system", "content": SYS_PROMPT}, {"role": "user", "content": user_msg}]},
                )
                r.raise_for_status()
                j = r.json()
                txt = (((j.get("choices") or [{}])[0]).get("message") or {}).get("content", "")
                um = j.get("usage") or {}
                tin, tout = int(um.get("prompt_tokens", 0)), int(um.get("completion_tokens", 0))
        outline = _normalize_outline(_parse_json_obj(txt), images)
        ms = int((time.perf_counter() - t0) * 1000)
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO llm_usage_logs (task_key, provider, model, ok, latency_ms, tokens_in, tokens_out, thoughts_tokens, error) VALUES ('ppt',%s,%s,TRUE,%s,%s,%s,%s,'')",
                            (pkey, model, ms, tin, tout, tth))
            conn.commit()
        return {"outline": outline, "images": images, "provider": pkey, "model": model, "fallback_reason": ""}
    except Exception as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO llm_usage_logs (task_key, provider, model, ok, latency_ms, tokens_in, tokens_out, error) VALUES ('ppt',%s,%s,FALSE,%s,0,0,%s)",
                            (pkey, model, ms, str(exc)[:220]))
            conn.commit()
        out = _fallback_outline(prompt, context, images, language, slide_count)
        return {"outline": out, "images": images, "provider": pkey, "model": model, "fallback_reason": str(exc)[:140]}
