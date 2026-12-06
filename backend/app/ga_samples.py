"""Local test material for the GPT agent (dev only, DISCOVERY_ALLOW_SAMPLES=1). Everything here is clearly fake:
the brand 'Lumeo' lives on lumeo-lighting.example, the search service is a mock of the Responses API shape, and the
'local test model' writes from templates — its output is always labelled as not coming from GPT."""
import asyncio
import io
import json
import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BRAND_PAGE = ("https://www.lumeo-lighting.example/products/tl-20",
              "Lumeo TL-20 Track Spotlight – Lumeo Lighting",
              "TL-20 Track Spotlight. Power: 20W. CCT options: 3000K / 4000K. CRI Ra>90. Beam angles 24° and 36°. "
              "Anti-glare honeycomb optics, 3-circuit track adapter. Finish: black or white. Updated 2026-09-15.")
STATE = {"search_timeout": False, "site_down": False}


def lamp_photo() -> bytes:
    """A track spotlight hanging on a thin cable, with a white nameplate and a translucent diffuser, on a soft studio gradient."""
    w, h = 900, 1100
    y = np.linspace(0, 1, h)[:, None]
    bg = (246 - 10 * y) * np.ones((h, w))
    img = Image.fromarray(np.dstack([bg, bg, bg + 2]).clip(0, 255).astype(np.uint8), "RGB")
    shadow = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shadow).ellipse((300, 960, 600, 1010), fill=70)
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    img = Image.composite(Image.new("RGB", (w, h), (205, 205, 207)), img, shadow)
    d = ImageDraw.Draw(img)
    d.line((450, 0, 450, 330), fill=(28, 28, 30), width=2)          # 细吊线
    d.rectangle((420, 320, 480, 360), fill=(40, 40, 44))            # 吊座
    d.rounded_rectangle((330, 360, 570, 760), radius=30, fill=(52, 54, 60))  # 灯体
    d.rectangle((345, 380, 365, 740), fill=(85, 88, 96))            # 高光
    d.rectangle((395, 470, 505, 525), fill=(236, 236, 232))         # 铭牌
    d.text((403, 478), "LUMEO TL-20", fill=(30, 30, 30))
    d.text((403, 498), "20W 3000K", fill=(30, 30, 30))
    over = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(over).ellipse((350, 740, 550, 860), fill=(255, 244, 214, 150))  # 半透明灯罩
    img = Image.alpha_composite(img.convert("RGBA"), over).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def spec_pdf() -> bytes:
    from weasyprint import HTML
    html = """<html><body style="font-family:'WenQuanYi Zen Hei','DejaVu Sans',sans-serif;font-size:12px">
    <h1>Lumeo TL-20 Track Spotlight · Specification</h1>
    <p>Model: TL-20-3K-24 · Brand website: www.lumeo-lighting.example</p>
    <table border="1" cellpadding="4"><tr><td>Power</td><td>20W</td></tr><tr><td>CCT</td><td>3000K</td></tr><tr><td>CRI</td><td>Ra&gt;90</td></tr>
    <tr><td>Beam</td><td>24°</td></tr><tr><td>Price</td><td>USD 18.50/pc, EXW Zhongshan, MOQ 500 pcs</td></tr><tr><td>Lead time</td><td>25 days after deposit</td></tr></table>
    <p>Anti-glare honeycomb optics. Suitable for retail and hotel accent lighting.</p></body></html>"""
    return HTML(string=html).write_pdf()


def proposal_docx() -> bytes:
    import docx
    d = docx.Document()
    d.add_heading("酒店大堂重点照明方案（草稿）", 1)
    d.add_paragraph("推荐使用 TL-20-3K-24 导轨射灯，功率 20W，色温 3000K，显色指数 Ra>90，营造温暖的大堂氛围。")
    d.add_paragraph("报价：USD 18.50/pc，EXW 中山，起订量 500 pcs；交期为收到定金后 25 天。")
    d.add_paragraph("我们的灯具质量非常好，绝对是市场上最好的，保证十年不坏。")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def quote_xlsx() -> bytes:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Quote USD"
    ws.append(["Item", "Model", "Qty", "Unit Price (USD)"])
    for row in (["Track spotlight", "TL-20-3K-24", 500, 18.5], ["Downlight", "DL-12", 300, 9.8], ["Magnetic track 2m", "MG-48-2M", 120, 22.0]):
        ws.append(row)
    ws2 = wb.create_sheet("Notes")
    ws2.append(["Remark", "Value"])
    ws2.append(["Terms", "EXW Zhongshan"])
    ws2.append(["Validity", "30 days"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def search_transport() -> httpx.MockTransport:
    """Mock of POST /v1/responses with the web_search tool, in the documented output shape."""
    async def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "www.lumeo-lighting.example" and STATE.get("site_down"):
            raise httpx.ConnectError("simulated: brand site unreachable", request=req)
        if req.url.host == "www.lumeo-lighting.example":
            return httpx.Response(200, headers={"content-type": "text/html"},
                                  html=f"<html><head><title>{BRAND_PAGE[1]}</title></head><body><h1>{BRAND_PAGE[1]}</h1><p>{BRAND_PAGE[2]}</p></body></html>")
        if STATE["search_timeout"]:
            await asyncio.sleep(0.05)
            raise httpx.ReadTimeout("simulated timeout", request=req)
        query = json.loads(req.content).get("input", "")
        text = f"Lumeo lists the TL-20 Track Spotlight at 20W with 3000K / 4000K options and CRI Ra>90 on its official product page."
        return httpx.Response(200, json={"output": [
            {"type": "web_search_call", "id": "ws_sample", "status": "completed",
             "action": {"type": "search", "query": query, "sources": [{"type": "url", "url": BRAND_PAGE[0], "title": BRAND_PAGE[1]}]}},
            {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text,
             "annotations": [{"type": "url_citation", "start_index": 0, "end_index": len(text), "url": BRAND_PAGE[0], "title": BRAND_PAGE[1]}]}]}]})
    return httpx.MockTransport(handler)
