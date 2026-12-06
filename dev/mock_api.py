#!/usr/bin/env python3
"""本地预览用的假后端：提供静态页面 + /api/v1 的内存假数据，方便不连真实服务器调试界面。

用法：python3 dev/mock_api.py [端口]      然后打开 http://127.0.0.1:8769/
登录：任意账号 + 任意密码。数据全部是虚构的，重启即还原；不会访问任何外部服务。
"""
import json, os, re, sys, time
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T0 = time.time()
RESEARCH_SECS, DISCOVERY_SECS, DRAFT_SECS = 7, 8, 2.5


def research(name, grade="A"):
    return {
        "fit_grade": grade, "fit_score": 92 if grade == "A" else 74,
        "executive_summary": f"{name} 是本地成熟的工程照明方案商，自营品牌并承接商业空间项目，与 Artdon 轨道灯 / 磁吸灯高度契合。",
        "company_profile": {"business_type": "工程照明集成商 / 分销商", "headquarters_address": "98/11 Example Street, District 1",
                            "scale_and_showrooms": "2 个展厅 · 1 个仓库", "brands_carried": "自有品牌", "decision_makers": "采购总监（待核实）"},
        "contacts_verified": {"website": "https://example.com", "emails": ["sales@example.com"], "phones": ["+84 90 000 0000"], "whatsapp": [],
                              "socials": [{"platform": "Facebook", "url": "https://facebook.com/example"}]},
        "website_products": [{"name": "轨道射灯", "category": "室内照明", "highlights": "商业货架重点照明", "url": "https://example.com/track", "image": "p0.jpg"},
                             {"name": "嵌入式筒灯", "category": "室内照明", "highlights": "办公与商业综合体", "url": "https://example.com/downlight", "image": "p1.jpg"},
                             {"name": "线形灯", "category": "室内照明", "highlights": "办公线性照明", "url": "https://example.com/linear", "image": ""}],
        "gallery": [{"file": f"g{i}.jpg", "kind": "project", "caption": "", "page": ""} for i in range(5)],
        "project_cases": [{"name": "Example Mall", "sector": "商业综合体", "details": "3 层零售空间重点照明", "url": "https://example.com/case1", "image": "c0.jpg"},
                          {"name": "Example Office Tower", "sector": "办公", "details": "12 层办公照明改造", "url": "", "image": "c1.jpg"}],
        "external_intel": {"key_findings": ["近两年新增 2 个展厅", "公开招聘照明设计师，项目量在增长"],
                           "web_sources": [{"title": "公司新闻", "url": "https://example.com/news"}]},
        "artdon_opportunity": {"pitch_angle": "以深防眩轨道射灯与 48V 磁吸系统切入其商业空间项目选型库。",
                               "matched_artdon_products": [{"name": "TL-20 导轨射灯", "reason": "与其零售项目功率档一致", "url": "https://artdonlighting.com/tl-20"},
                                                           {"name": "MG-48 磁吸轨道灯", "reason": "补足其磁吸产品线", "url": "https://artdonlighting.com/mg-48"}],
                               "risks_and_unknowns": ["采购决策人未公开", "年采购规模未知"]},
    }


def lead(i, name, country, domain, **kw):
    d = {"id": i, "name": name, "country": country, "domain": domain, "email": f"sales@{domain}", "phone": "+84 90 000 00%02d" % i,
         "tz_offset": 7, "source": "discovery", "status": "pending_confirm", "in_crm": False, "touch_count": 0, "draft_status": "",
         "research_status": "pending", "research_json": {}, "researched_at": "2026-12-06T00:09:51+00:00", "profile_json": {}, "ai_note": "", "manual_takeover": False}
    d.update(kw)
    return d


LEADS = [
    lead(1, "Mestar Lighting", "Vietnam", "mestar.example", status="in_crm", in_crm=True, touch_count=3, draft_status="pending_approval",
         research_status="done", research_json=research("Mestar Lighting"), ai_note="成熟工程照明集成商，建议优先跟进。"),
    lead(2, "Lumina Bangkok", "Thailand", "lumina.example", research_status="done", research_json=research("Lumina Bangkok", "B")),
    lead(3, "Saigon Light House", "Vietnam", "slh.example"),
    lead(4, "KL Bright Trading", "Malaysia", "klbright.example", email=""),
    lead(5, "Jakarta Lumen", "Indonesia", "jlumen.example", status="in_crm", in_crm=True, touch_count=3, draft_status="scheduled",
         research_status="done", research_json=research("Jakarta Lumen", "B")),
]
TOUCHES = {}
CAMPS = [{"id": 1, "name": "越南每日搜客", "country": "Vietnam", "city": "Ho Chi Minh City", "keywords": "commercial lighting distributor", "schedule_hour_utc": 1, "enabled": True},
         {"id": 2, "name": "泰国每日搜客", "country": "Thailand", "city": "Bangkok", "keywords": "track light importer", "schedule_hour_utc": 2, "enabled": False}]
RUNS = [{"id": 8, "country": "Malaysia", "city": "Kuala Lumpur", "keywords": "lighting distributor", "status": "done", "found_raw": 5,
         "verified_sites": 4, "created_leads": 4, "skipped_duplicates": 0, "error": "", "_end": 0}]
CATALOG = [{"id": i, "name": f"Artdon Product {i}", "url": f"https://artdonlighting.com/p{i}"} for i in range(1, 79)]
TIMERS = {}


def email_html(name):
    return (f"<html><body style='font-family:sans-serif;background:#eef2f7;padding:20px'><div style='max-width:600px;margin:auto;background:#fff;"
            f"padding:22px;border-radius:8px'><h2>Hello {name} team,</h2><p>We are Artdon Lighting, an OEM/ODM maker of track and magnetic "
            f"lighting. Based on your retail projects, these two products may fit:</p><ul><li><b>TL-20</b> 20W track spotlight, deep anti-glare"
            f"</li><li><b>MG-48</b> 48V magnetic track system</li></ul><p>May I send a data sheet and price list?</p><p>Best regards,<br>Artdon "
            f"Lighting Sales Team</p></div></body></html>")


def mk_touches(ld, status="pending_approval"):
    TOUCHES[ld["id"]] = [{"k": k, "subject": f"{'Re: ' if k > 1 else ''}Track & magnetic lighting for {ld['name']} projects",
                          "body": f"Hello {ld['name']} team,\n\nWe are Artdon Lighting...\n\nBest regards,\nArtdon Lighting Sales Team",
                          "html_body": email_html(ld["name"]) if k == 1 else "", "status": status,
                          "scheduled_utc": "2026-12-%02dT02:30:00Z" % (7 + (k - 1) * 3)} for k in (1, 2, 3)]
    ld.update(touch_count=3, draft_status=status)
    return TOUCHES[ld["id"]]


mk_touches(LEADS[0]); mk_touches(LEADS[4], "scheduled")


def settle():
    """把到时间的后台任务标记为完成（背调、搜客）。"""
    now = time.time()
    for ld in LEADS:
        t = TIMERS.get(("res", ld["id"]))
        if t and now >= t:
            TIMERS.pop(("res", ld["id"]))
            ld.update(research_status="done", research_json=research(ld["name"], "B"), ai_note="背调完成（假数据）。")
    for r in RUNS:
        if r["status"] == "running" and now >= r["_end"]:
            r.update(status="done", found_raw=3, verified_sites=2, created_leads=2)
            n = max(x["id"] for x in LEADS)
            LEADS.insert(0, lead(n + 1, f"New Lead {n + 1} Lighting", r["country"], f"new{n + 1}.example"))
            LEADS.insert(0, lead(n + 2, f"New Lead {n + 2} Trading", r["country"], f"new{n + 2}.example"))


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def out(self, obj, code=200, ctype="application/json"):
        b = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(n) or b"{}") if n else {}
        except Exception:
            return {}

    def api(self, method):
        settle()
        p = self.path.split("?")[0][len("/api/v1"):]
        j = self.body() if method != "GET" else {}
        if p == "/health": return self.out({"ok": True, "db": "ok", "redis": "ok"})
        if p == "/auth/login": return self.out({"token": "mock-token"})
        if "mock-token" not in (self.headers.get("Authorization") or ""): return self.out({"detail": "未登录"}, 401)
        if p == "/auth/me": return self.out({"username": "admin"})
        if p == "/erp/sync-status": return self.out({"total": 120, "missing_cost": 1, "fx_as_of": "2026-12-05"})
        if p in ("/quotes", "/orders", "/docs", "/llm/usage") and method == "GET": return self.out([])
        if p == "/llm/providers": return self.out([{"provider": "openai", "display_name": "OpenAI", "has_key": True}, {"provider": "gemini", "display_name": "Gemini", "has_key": True}])
        if p == "/llm/tasks": return self.out([{"task_key": "letter", "task_name": "开发信", "mode": "real", "provider": "openai"}])
        if p == "/inbox": return self.out({"leads_pending": [], "quotes_pending": [], "docs_pending": []})
        if p == "/catalog/products": return self.out(CATALOG)
        if p == "/catalog/sync": time.sleep(1); return self.out({"synced": len(CATALOG)})
        if p == "/discovery/campaigns": return self.out(CAMPS)
        if p == "/discovery/runs": return self.out([{k: v for k, v in r.items() if k != "_end"} for r in RUNS])
        m = re.match(r"/discovery/campaigns/(\d+)$", p)
        if m:
            c = next(x for x in CAMPS if x["id"] == int(m[1])); c["enabled"] = bool(j.get("enabled")); return self.out(c)
        if p == "/discovery/run":
            c = next((x for x in CAMPS if x["id"] == j.get("campaign_id")), j)
            RUNS.insert(0, {"id": RUNS[0]["id"] + 1, "country": c.get("country", ""), "city": c.get("city", ""), "keywords": c.get("keywords", ""),
                            "status": "running", "found_raw": 0, "verified_sites": 0, "created_leads": 0, "skipped_duplicates": 0, "error": "",
                            "_end": time.time() + DISCOVERY_SECS})
            return self.out({"run_id": RUNS[0]["id"], "status": "running"})
        if p == "/leads" and method == "GET": return self.out(LEADS)
        if p == "/leads" and method == "POST":
            n = max(x["id"] for x in LEADS) + 1; LEADS.insert(0, lead(n, j.get("name") or "Test Co.", "—", j.get("domain") or f"t{n}.example")); return self.out({"deduped": False, "lead": LEADS[0]})
        if p == "/leads/import-csv": return self.out({"created": 0, "skipped_duplicates": 1})
        if p == "/leads/research-pending":
            ids = [x["id"] for x in LEADS if x["research_status"] in ("pending", "failed") and x["status"] != "dropped"]
            for k, i in enumerate(ids):
                next(x for x in LEADS if x["id"] == i)["research_status"] = "running"; TIMERS[("res", i)] = time.time() + RESEARCH_SECS + k * 2
            return self.out({"queued": len(ids), "lead_ids": ids})
        if p == "/leads/bulk-confirm":
            n = 0
            for x in LEADS:
                if x["status"] == "pending_confirm": x.update(status="in_crm", in_crm=True); n += 1
            return self.out({"confirmed": n})
        m = re.match(r"/leads/(\d+)(/.*)?$", p)
        if m:
            ld = next((x for x in LEADS if x["id"] == int(m[1])), None)
            if not ld: return self.out({"detail": "线索不存在"}, 404)
            sub = m[2] or ""
            if sub == "": return self.out({"lead": ld, "touches": TOUCHES.get(ld["id"], []), "messages": []})
            if sub == "/research" and method == "POST":
                ld["research_status"] = "running"; TIMERS[("res", ld["id"])] = time.time() + RESEARCH_SECS; return self.out({"lead_id": ld["id"], "research_status": "running"})
            if sub == "/research": return self.out(ld)
            mi = re.match(r"/research/image/([cpg])(\d+)\.jpg$", sub)
            if mi:  # 假图片：一块带编号的色块，只为了调试图片墙
                hue = (ord(mi[1]) * 47 + int(mi[2]) * 61) % 360
                svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 400 300'><rect width='400' height='300' fill='hsl({hue} 45% 42%)'/>"
                       f"<text x='200' y='165' font-size='44' fill='#fff' text-anchor='middle' font-family='sans-serif'>{mi[1]}{mi[2]}</text></svg>")
                return self.out(svg.encode(), ctype="image/svg+xml")
            if sub == "/dossier.pdf": return self.out(b"%PDF-1.4\n% mock dossier\n", ctype="application/pdf")
            if sub == "/confirm-crm": ld.update(status="in_crm", in_crm=True); return self.out(ld)
            if sub == "/drop": ld.update(status="dropped"); return self.out(ld)
            if sub in ("/outreach/draft", "/onboard-and-draft"):
                time.sleep(DRAFT_SECS)
                if sub == "/onboard-and-draft": ld.update(status="in_crm", in_crm=True)
                ts = mk_touches(ld)
                if j.get("subject"): ts[0].update(subject=j["subject"], body=j.get("body", ""), html_body="")
                return self.out({"lead": ld, "generated_by": "mock", "touches": ts, "matched_products": [{"name": "TL-20", "url": "https://artdonlighting.com/tl-20"}], "matched_projects": []})
            if sub == "/outreach/approve":
                for t in TOUCHES.get(ld["id"], []): t["status"] = "scheduled"
                ld["draft_status"] = "scheduled"; return self.out({"scheduled": 3, "touches": TOUCHES.get(ld["id"], [])})
        return self.out({"detail": "mock 未实现：" + method + " " + p}, 404)

    def do_GET(self):
        return self.api("GET") if self.path.startswith("/api/v1/") else super().do_GET()

    def do_POST(self): return self.api("POST")
    def do_PUT(self): return self.api("PUT")
    def do_PATCH(self): return self.api("PATCH")


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8769
    print(f"mock backend + static files: http://127.0.0.1:{port}/")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
