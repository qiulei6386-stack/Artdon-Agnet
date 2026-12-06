#!/usr/bin/env python3
"""Acceptance checks for enterprise research, against the LOCAL stack with local samples (never production).

  python3 dev/reset_local_db.py   # 先停服务、重置本地库，再启动 dev/run_local.sh
  python3 dev/research_acceptance.py
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from local_login import login  # noqa: E402

BASE = os.environ.get("BASE", "http://127.0.0.1:8100") + "/api/v1"
results: list[tuple[str, bool, str]] = []
TOK: dict[str, str] = {}


def call(method: str, path: str, body: dict | None = None, user: str = "admin", raw: bool = False):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json", **({"Authorization": "Bearer " + TOK[user]} if user in TOK else {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
            return (r.status, data) if raw else json.loads(data or b"{}")
    except urllib.error.HTTPError as e:
        return {"_status": e.code, **json.loads(e.read() or b"{}")}


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def wait(cond, timeout: int = 60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = cond()
        if v:
            return v
        time.sleep(1)
    return None


CFG = {"market": {"country": "Vietnam", "city": "", "timezone": "Asia/Ho_Chi_Minh"}, "customer_types": ["distributor", "contractor", "showroom"],
       "product_terms": "commercial lighting, track light", "channels": {"web": {"enabled": True, "sources": ["company_site", "trade_show"]}, "youtube": {"enabled": True}},
       "per_channel_limit": 1, "target_new": 10, "sample": "research_demo"}


def search() -> dict:
    rid = call("POST", "/discovery/run", {"config": CFG})["run_id"]
    return wait(lambda: (lambda d: d if d["status"] not in ("queued", "running") else None)(call("GET", f"/discovery/runs/{rid}")))


def tasks_of(lead: int) -> list:
    return [t for t in call("GET", "/research/timeline/tasks") if t["lead_id"] == lead]


def main() -> None:
    TOK["admin"] = login(BASE, "admin", "local-admin")
    TOK["sales2"] = login(BASE, "sales2", "local-sales2")
    call("PUT", "/research/settings", {"threshold": 85, "dev_slow_directory": True})

    print("\n一、84 / 85 / 重复 85：自动任务数 0 / 1 / 1")
    run1 = search()
    by = {g["name"] + "|" + g["domain"]: g for g in run1["companies"]}
    sb = next(g for g in run1["companies"] if g["domain"] == "saigonbeam.example")
    ht = next(g for g in run1["companies"] if g["domain"] == "hanoitrack.example")
    s_sb, s_ht = call("GET", f"/research/leads/{sb['lead_id']}"), call("GET", f"/research/leads/{ht['lead_id']}")
    check("Hanoi Track Pro 初筛 84，没有自动任务", s_ht["screening"]["score"] == 84 and not tasks_of(ht["lead_id"]), f"{s_ht['screening']['score']} 分，任务 {len(tasks_of(ht['lead_id']))}")
    check("Saigon Beam 初筛 85，自动建立 1 个任务", s_sb["screening"]["score"] == 85 and len(tasks_of(sb["lead_id"])) == 1, f"{s_sb['screening']['score']} 分，任务 {len(tasks_of(sb['lead_id']))}")
    search()  # 背调仍在进行（目录来源被放慢），同一家再次以 85 分命中
    s2 = call("GET", f"/research/leads/{sb['lead_id']}")
    check("同一家第二次 85 分：任务仍是 1 个", s2["screening"]["score"] == 85 and len(tasks_of(sb["lead_id"])) == 1, f"第二次 {s2['screening']['score']} 分，任务 {len(tasks_of(sb['lead_id']))}")
    call("PUT", "/research/settings", {"dev_slow_directory": False})

    print("\n二、三个来源、同名不误并、地址冲突")
    check("Saigon Beam 保留官网、展会目录、YouTube 三个来源", sorted(s["source_kind"] for s in sb["sources"]) == ["company_site", "trade_show", "youtube_video"], str([s["source_kind"] for s in sb["sources"]]))
    lumen = [g for g in run1["companies"] if g["name"] == "Lumen Asia"]
    check("两家同名 Lumen Asia 是两个不同客户", len(lumen) == 2 and len({g["lead_id"] for g in lumen}) == 2, str([(g["lead_id"], g["domain"]) for g in lumen]))
    tid = tasks_of(sb["lead_id"])[0]["id"]
    t = wait(lambda: (lambda x: x if x["task"]["status"] not in ("queued", "running") else None)(call("GET", f"/research/tasks/{tid}")), 90)
    rep_id = t["reports"][-1]["id"]
    rep = call("GET", f"/research/reports/{rep_id}?mark_read=false")
    conf = rep["report_json"]["conflicts"]
    urls = {e["id"]: e["url"] for e in rep["report_json"]["evidence"]}
    check("报告记录地址冲突，并能点回来源", bool(conf) and conf[0]["topic"] == "地址" and all(urls.get(i) for o in conf[0]["options"] for i in o["evidence_ids"]),
          conf[0]["detail"][:70] if conf else "无")
    status, pdf = call("GET", f"/research/reports/{rep_id}/pdf", raw=True)
    try:
        import pymupdf
        text = "".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf"))
        check("PDF 里能看到冲突原因与来源链接", "地址" in text and "District 7" in text and "vietnamlightexpo.example" in text, f"{len(pdf) // 1024} KB")
    except ImportError:
        check("PDF 已生成", status == 200 and pdf[:4] == b"%PDF", f"{len(pdf) // 1024} KB（未装 pymupdf，未检查文字）")
    missing = [m["source"] for m in t["task"]["missing_json"]]
    check("实际不可用的渠道被列出", any("Gemini" in m for m in missing), "；".join(missing))

    print("\n三、未读、两个账号阅读状态独立、PDF 失败只重试 PDF")
    u_a, u_b = call("GET", "/research/unread-count")["unread"], call("GET", "/research/unread-count", user="sales2")["unread"]
    call("GET", f"/research/reports/{rep_id}")  # admin 打开
    u_a2, u_b2 = call("GET", "/research/unread-count")["unread"], call("GET", "/research/unread-count", user="sales2")["unread"]
    check("admin 打开后已读，sales2 仍未读", u_a2 == u_a - 1 and u_b2 == u_b, f"admin {u_a}→{u_a2}，sales2 {u_b}→{u_b2}")
    call("PUT", "/research/settings", {"dev_fail_pdf_next": True})
    t2 = call("POST", "/research/tasks", {"lead_id": sb["lead_id"], "mode": "rerun"})["task_id"]
    t2d = wait(lambda: (lambda x: x if x["task"]["status"] not in ("queued", "running") else None)(call("GET", f"/research/tasks/{t2}")), 90)
    r2 = t2d["reports"][-1]
    check("PDF 生成失败时结构化报告仍保存", r2["pdf_status"] == "failed" and call("GET", f"/research/reports/{r2['id']}?mark_read=false")["report_json"]["company"]["name"], f"报告 v{r2['version']} · PDF {r2['pdf_status']}")
    used = t2d["task"]["queries_used"]
    rp = call("POST", f"/research/reports/{r2['id']}/retry-pdf")
    t2e = call("GET", f"/research/tasks/{t2}")
    check("只重试 PDF：成功且没有再花查询", rp["pdf_status"] == "ready" and t2e["task"]["queries_used"] == used, f"查询次数 {used} → {t2e['task']['queries_used']}")
    check("v2 没有新结论：读过 v1 的 admin 不再收到未读", call("GET", "/research/unread-count")["unread"] == u_a2, f"admin 未读 {call('GET', '/research/unread-count')['unread']}")

    print("\n四、选中 3 家入库，第 4 家继续待审；空选、已入库、重复提交、旧版本")
    others = [ht] + lumen
    for g in others:
        call("POST", "/research/tasks", {"lead_id": g["lead_id"], "mode": "manual"})
    for g in others:
        wait(lambda: any(t["status"] not in ("queued", "running") for t in tasks_of(g["lead_id"])), 60)
    latest = {r["lead_id"]: r for r in call("GET", "/research/reports?view=all")["items"]}
    empty = call("POST", "/research/review", {"items": [], "decision": "onboard"})
    check("空选不提交（400，零动作）", empty.get("_status") == 400, empty.get("detail", ""))
    pick = [{"lead_id": g["lead_id"], "report_id": latest[g["lead_id"]]["id"]} for g in others]
    r = call("POST", "/research/review", {"items": pick + pick[:1], "decision": "onboard", "batch_key": "acc-1"})
    check("选中 3 家（含重复 1 条）→ 去重后 3 家成功入库", r["unique"] == 3 and r["summary"].get("onboarded") == 3, json.dumps(r["summary"], ensure_ascii=False))
    sb_lead = [x for x in call("GET", "/research/reports?view=all")["items"] if x["lead_id"] == sb["lead_id"]][0]
    check("第 4 家（Saigon Beam）继续待审", not sb_lead["in_crm"], "in_crm = False")
    again = call("POST", "/research/review", {"items": pick, "decision": "onboard", "batch_key": "acc-1"})
    check("重复提交同一批：返回已入库，不产生重复", again["summary"] == {"already_onboarded": 3}, json.dumps(again["summary"], ensure_ascii=False))
    conflict = call("POST", "/research/review", {"items": [{"lead_id": sb["lead_id"], "report_id": sb_lead["id"]}], "decision": "onboard"})
    check("主体冲突的客户：需要复核，未入库", conflict["results"][0]["result"] == "needs_review", conflict["results"][0]["reason"])
    old = call("POST", "/research/review", {"items": [{"lead_id": sb["lead_id"], "report_id": rep_id}], "decision": "onboard"})
    check("提交旧版本报告：提示已有新版", old["results"][0]["result"] == "needs_review" and "新版" in old["results"][0]["reason"], old["results"][0]["reason"])

    print("\n五、CRM 可点回背调与最初的搜索任务；时间线")
    d = call("GET", f"/research/reports/{latest[ht['lead_id']]['id']}?mark_read=false")
    check("报告关联最初的搜索运行与客户", d["first_run_id"] == run1["run_id"] and d["lead"]["in_crm"], f"运行 #{d['first_run_id']} · 客户 #{d['lead']['id']} 已入库")
    tl = call("GET", f"/research/timeline/lead/{ht['lead_id']}")["items"]
    kinds = [i["kind"] for i in tl]
    check("客户时间线串起搜客、初筛、背调、报告与入库决定（含执行人）", all(k in kinds for k in ("discovery", "screened", "report_published", "review"))
          and any(i["kind"] == "review" and i["actor"] == "admin" for i in tl), " → ".join(dict.fromkeys(kinds)))

    bad = [x for x in results if not x[1]]
    print(f"\n合计 {len(results)} 项，通过 {len(results) - len(bad)}，失败 {len(bad)}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
