#!/usr/bin/env python3
"""Acceptance checks for the lead-search agent, run against the LOCAL stack (dev/run_local.sh) with local samples.

  python3 dev/acceptance_test.py            # 默认 http://127.0.0.1:8100，账号 admin / local-admin
Needs a fresh local database for check ② (the sample company must not exist yet). Never point this at production:
it creates plans and runs with the built-in samples, and only works where DISCOVERY_ALLOW_SAMPLES=1.
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from local_login import login  # noqa: E402

BASE = os.environ.get("BASE", "http://127.0.0.1:8100") + "/api/v1"
DB = os.environ.get("DATABASE_URL", "postgresql://soulighting:soulighting@127.0.0.1:55432/soulighting")
TOKEN = ""
results: list[tuple[str, bool, str]] = []


def call(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json", **({"Authorization": "Bearer " + TOKEN} if TOKEN else {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def wait_run(run_id: int, until=("done", "partial", "failed"), timeout: int = 40) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = call("GET", f"/discovery/runs/{run_id}")
        if d["status"] in until:
            return d
        time.sleep(1)
    return d


def cfg(sample: str, country="Vietnam", city="Ho Chi Minh City", tz="Asia/Ho_Chi_Minh", terms="commercial lighting, track spotlight") -> dict:
    return {"market": {"country": country, "city": city, "timezone": tz}, "customer_types": ["distributor"], "product_terms": terms,
            "local_synonyms": "đèn ray", "exclude_terms": "solar",
            "channels": {"web": {"enabled": True, "sources": ["company_site"]}, "linkedin": {"enabled": True}, "youtube": {"enabled": True}},
            "target_new": 5, "per_channel_limit": 1, "sample": sample}


def main() -> None:
    global TOKEN
    TOKEN = login(BASE, os.environ.get("ADMIN_USER", "admin"), os.environ.get("ADMIN_PASSWORD", "local-admin"))

    print("\n① 建计划：越南·胡志明市·商业照明经销商，每周一当地 09:30；临时改词立即搜索不覆盖原计划")
    plan = call("POST", "/discovery/campaigns", {"name": "越南·胡志明市·商业照明经销商", "enabled": True, "config": cfg("three_channels"),
                                                   "rule": {"kind": "weekly", "days": [0], "time": "09:30", "timezone": "Asia/Ho_Chi_Minh"}})
    nr = plan["next_run"]
    check("下次执行为周一当地 09:30，北京 10:30", nr["local"].endswith("09:30") and nr["local_weekday"] == "周一" and nr["bjt"].endswith("10:30"), f"{nr['local']} 当地 / 北京 {nr['bjt']}")
    r1 = call("POST", "/discovery/run", {"plan_id": plan["id"], "overrides": {"product_terms": "architectural lighting, downlight"}, "client_token": "acc-1"})
    r1b = call("POST", "/discovery/run", {"plan_id": plan["id"], "overrides": {"product_terms": "architectural lighting, downlight"}, "client_token": "acc-1"})
    check("重复点击只产生一次运行", r1["run_id"] == r1b["run_id"] and r1b["duplicate"], f"run #{r1['run_id']}")
    run1 = wait_run(r1["run_id"])
    p_after = [p for p in call("GET", "/discovery/campaigns") if p["id"] == plan["id"]][0]
    check("本次运行用临时关键词，原计划不变", run1["config"]["product_terms"] == "architectural lighting, downlight" and p_after["config"]["product_terms"] == "commercial lighting, track spotlight",
          f"运行：{run1['config']['product_terms']} / 计划：{p_after['config']['product_terms']}")

    print("\n② 三个渠道命中同一家企业：三条证据、一家新增；下一次只增加来源历史")
    sb = [g for g in run1["companies"] if g["domain"] == "www.saigonbeam.example" or g["domain"] == "saigonbeam.example"]
    chans = sorted({s["channel"] for s in sb[0]["sources"]}) if sb else []
    check("同一家公司有网页、LinkedIn、YouTube 三条证据", bool(sb) and chans == ["linkedin", "web", "youtube"] and len(sb[0]["sources"]) == 3, f"{chans}")
    check("只新增一家客户", run1["stats"]["new"] == 1, f"新增 {run1['stats']['new']} · 候选 {run1['stats']['candidates']} · 来源 {sum(run1['stats']['channel_hits'].values())}")
    lead_id = sb[0]["lead_id"] if sb else None
    r2 = wait_run(call("POST", "/discovery/run", {"plan_id": plan["id"]})["run_id"])
    hist = call("GET", f"/leads/{lead_id}/discovery-history") if lead_id else {"sources": [], "runs": []}
    check("再次发现：不新增，记为已有客户", r2["stats"]["new"] == 0 and r2["stats"]["existing"] == 1, f"新增 {r2['stats']['new']} · 已有 {r2['stats']['existing']}")
    check("公司发现历史增加为两次运行、六条来源", hist["runs"] == sorted([run1["run_id"], r2["run_id"]]) and len(hist["sources"]) == 6, f"运行 {hist['runs']} · 来源 {len(hist['sources'])}")

    print("\n③ YouTube 配额不足、网页有结果：部分成功；只重试 YouTube")
    r3 = wait_run(call("POST", "/discovery/run", {"config": cfg("youtube_quota", city="", terms="architectural lighting")})["run_id"])
    yt = [c for c in r3["channel_runs"] if c["channel"] == "youtube"]
    check("运行状态为部分成功，YouTube 显示配额不足", r3["status"] == "partial" and yt and yt[0]["status"] == "quota", f"{r3['status']} · YouTube {yt[0]['status'] if yt else '-'}")
    check("网页渠道仍有结果", any(c["channel"] == "web" and c["status"] == "ok" and c["hit_count"] > 0 for c in r3["channel_runs"]))
    li = [c for c in r3["channel_runs"] if c["channel"] == "linkedin"]
    check("LinkedIn 显示为网页检索方式", bool(li) and li[0]["method"] == "web_search", "网页检索 · LinkedIn 企业页")
    call("POST", f"/discovery/runs/{r3['run_id']}/retry")
    time.sleep(1)
    r3b = wait_run(r3["run_id"])
    web_attempts = [c for c in r3b["channel_runs"] if c["channel"] == "web"]
    yt_attempts = [c for c in r3b["channel_runs"] if c["channel"] == "youtube"]
    check("重试只多出一条 YouTube 执行，网页没有重跑", len(web_attempts) == 1 and len(yt_attempts) == 2 and yt_attempts[-1]["status"] == "ok", f"网页 {len(web_attempts)} 次 · YouTube {len(yt_attempts)} 次")
    check("重试后运行完成", r3b["status"] == "done", r3b["status"])

    print("\n④ 两个计划同时到期各产生一次运行；旧记录不编造搜索词与事件时间")
    import psycopg
    pa = call("POST", "/discovery/campaigns", {"name": "同时到期 A", "enabled": True, "config": cfg("zero"), "rule": {"kind": "daily", "time": "08:00", "timezone": "Asia/Bangkok"}})
    pb = call("POST", "/discovery/campaigns", {"name": "同时到期 B", "enabled": True, "config": cfg("zero", country="Thailand", city="Bangkok", tz="Asia/Bangkok"), "rule": {"kind": "daily", "time": "08:00", "timezone": "Asia/Bangkok"}})
    with psycopg.connect(DB) as conn:
        conn.execute("UPDATE lead_search_campaigns SET next_run_at = date_trunc('minute', now()) - interval '1 minute' WHERE id = ANY(%s)", ([pa["id"], pb["id"]],))
    deadline = time.time() + 45
    runs = []
    while time.time() < deadline:
        runs = [r for r in call("GET", "/discovery/runs") if r["plan_id"] in (pa["id"], pb["id"]) and r["trigger"] == "schedule"]
        if len(runs) >= 2:
            break
        time.sleep(2)
    time.sleep(3)
    runs = [r for r in call("GET", "/discovery/runs") if r["plan_id"] in (pa["id"], pb["id"]) and r["trigger"] == "schedule"]
    per = {pid: sum(1 for r in runs if r["plan_id"] == pid) for pid in (pa["id"], pb["id"])}
    check("两个计划各一次定时运行", per[pa["id"]] == 1 and per[pb["id"]] == 1, f"{per}")
    legacy = [r for r in call("GET", "/discovery/runs") if r["legacy"]]
    if legacy:
        d = call("GET", f"/discovery/runs/{legacy[-1]['run_id']}")
        check("旧记录：触发方式与事件显示历史未记录，没有补造查询词", d["trigger"] == "历史未记录" and d["events"] == [] and d["channel_runs"] == [] and d["config"] is None,
              f"运行 #{d['run_id']}：{d['legacy_note'][:30]}…")
    else:
        check("旧记录检查", True, "本地库没有旧记录，跳过")

    bad = [r for r in results if not r[1]]
    print(f"\n合计 {len(results)} 项，通过 {len(results) - len(bad)}，失败 {len(bad)}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
