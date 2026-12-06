"""Local trial: real crawl + photo download + PDF, without the model step (no API keys on this machine)."""
import asyncio, json, os, sys, time, types
from pathlib import Path
backend, out = sys.argv[1], Path(sys.argv[2])
os.environ["PDF_DIR"] = str(out)
sys.path.insert(0, backend)
for name in ("app.db", "app.events", "app.llm_service", "app.catalog_sync"):
    m = types.ModuleType(name); sys.modules[name] = m
sys.modules["app.db"].pool = None
sys.modules["app.events"].emit_event = None
sys.modules["app.llm_service"].run_task = None
sys.modules["app.catalog_sync"].pick_matching_products = None
from app.deep_crawler import deep_crawl_company_site
from app.dossier_pdf import generate_lead_dossier_pdf, lead_image_dir
from app.lead_research import _merge_verified_items

async def one(i, name, country, dom):
    t = time.time()
    lead = {"id": i, "name": name, "country": country, "city": "", "domain": dom, "in_crm": False}
    c = await deep_crawl_company_site(dom, lead_image_dir(i))
    if not c.get("reachable"):
        print(f"#{i} {dom}: UNREACHABLE {c.get('error')}"); return
    r = {"executive_summary": "（本地试跑：未调用模型，结论与评级留空，只验证实拍图）", "fit_grade": "B", "fit_score": 0, "fit_reason": "",
         "company_profile": {}, "contacts_verified": {"website": c["final_url"], "emails": c["emails"][:5], "phones": c["phones"][:5], "whatsapp": c["whatsapp"], "socials": c["socials"]},
         "website_products": _merge_verified_items([], c["products_found"], "prod", 15),
         "project_cases": _merge_verified_items([], c["projects_found"], "case", 12),
         "gallery": c["gallery"][:18], "external_intel": {}, "artdon_opportunity": {}, "evidence_urls": c["evidence_urls"], "researched_at": "2026-12-06T00:00:00"}
    pdf = generate_lead_dossier_pdf(lead, r)
    (out / f"research_{i}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
    pi = sum(1 for x in r["website_products"] if x["image"]); ci = sum(1 for x in r["project_cases"] if x["image"])
    print(f"#{i} {dom}: {time.time()-t:.1f}s · 案例 {len(r['project_cases'])}（带图 {ci}）· 产品 {len(r['website_products'])}（带图 {pi}）· 图集 {len(r['gallery'])} · PDF {os.path.getsize(pdf)//1024} KB")

async def main():
    for i, row in enumerate(json.loads(sys.argv[3]), 1):
        await one(i, *row)
asyncio.run(main())
