#!/usr/bin/env python3
"""Acceptance checks for the GPT general agent against the LOCAL stack (dev/run_local.sh), using local test samples.

  python3 dev/ga_acceptance.py
Without GPT credentials the planner is the rule planner and texts come from the clearly labelled local test model;
image cut-out, file reading, spreadsheet maths, checks, persistence, isolation and retries run the real code.
"""
import csv
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("BASE", "http://127.0.0.1:8100") + "/api/v1"
TOK: dict[str, str] = {}
results: list[tuple[str, bool, str]] = []


def call(method, path, body=None, user="admin", raw=False):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json", **({"Authorization": "Bearer " + TOK[user]} if user in TOK else {})})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
            return data if raw else json.loads(data or b"{}")
    except urllib.error.HTTPError as e:
        return {"_status": e.code, **(json.loads(e.read() or b"{}") if not raw else {})}


def say(conv, content, mode="auto", files=(), user="admin"):
    """Send one chat message and read the whole SSE stream; returns (text, final event)."""
    req = urllib.request.Request(f"{BASE}/agent/conversations/{conv}/messages", method="POST",
                                 data=json.dumps({"content": content, "mode": mode, "file_ids": list(files)}).encode(),
                                 headers={"content-type": "application/json", "Authorization": "Bearer " + TOK[user]})
    text, last = "", {}
    with urllib.request.urlopen(req, timeout=120) as r:
        for line in r:
            line = line.decode().strip()
            if line.startswith("data:"):
                ev = json.loads(line[5:])
                if ev["type"] == "delta":
                    text += ev["text"]
                last = ev
    return text, last


def wait_task(tid, user="admin", timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = call("GET", f"/agent/tasks/{tid}", user=user)
        if d["task"]["status"] not in ("queued", "running"):
            return d
        time.sleep(1)
    return d


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


LOCKED = ["TL-20-3K-24", "20W", "3000K", "Ra>90", "USD 18.50/pc", "500 pcs", "EXW"]


def main():
    from PIL import Image
    import numpy as np
    TOK["admin"] = call("POST", "/auth/login", {"username": "admin", "password": "local-admin"})["token"]
    TOK["sales2"] = call("POST", "/auth/login", {"username": "sales2", "password": "local-sales2"})["token"]
    call("POST", "/agent/dev/state", {"search_timeout": False, "site_down": False})
    files = {f["name"]: f["id"] for f in call("POST", "/agent/dev/samples")}
    img, spec, prop, quote = files["lumeo-tl20-photo.jpg"], files["lumeo-tl20-spec.pdf"], files["hotel-lobby-proposal.docx"], files["quote-two-sheets.xlsx"]
    conv = call("POST", "/agent/conversations", {"title": "验收会话"})["id"]

    print("\n1. 同一会话：去背 → 白底")
    _, ev = say(conv, "去掉这张灯具图的背景", "去背", [img])
    d = wait_task(ev["task_id"])
    cut = next(x for x in d["task"]["result_json"]["deliverables"] if x["key"] == "cutout")["file_ids"][0]
    png = Image.open(io.BytesIO(call("GET", f"/agent/files/{cut}", raw=True)))
    src = Image.open(io.BytesIO(call("GET", f"/agent/files/{img}", raw=True)))
    a = np.asarray(png)
    check("透明 PNG：RGBA、有全透明像素、尺寸与原图一致", png.mode == "RGBA" and (a[..., 3] == 0).mean() > 0.5 and png.size == src.size, f"{png.mode} {png.size}，透明 {(a[..., 3] == 0).mean() * 100:.1f}%")
    check("细吊线保留（x=450 顶部 300 行不透明）", (a[0:300, 449:452, 3] > 0).any(axis=1).mean() > 0.97, f"{(a[0:300, 449:452, 3] > 0).any(axis=1).mean() * 100:.0f}% 行保留")
    check("铭牌保留且像素未改动", (a[470:525, 395:505, 3] == 255).all() and (a[470:525, 395:505, :3] == np.asarray(src.convert('RGB'))[470:525, 395:505]).all(), "铭牌区域 100% 不透明，RGB 与原图相同")
    _, ev2 = say(conv, "改白底，保留阴影")
    d2 = wait_task(ev2["task_id"])
    white_id = next(x for x in d2["task"]["result_json"]["deliverables"] if x["key"] == "white")["file_ids"][0]
    wim = np.asarray(Image.open(io.BytesIO(call("GET", f"/agent/files/{white_id}", raw=True))).convert("RGB"))
    check("白底版引用上一张透明图，原图与透明图保留", wim[5, 5].tolist() == [255, 255, 255] and d2["task"]["parent_task_id"] == d["task"]["id"] and call("GET", f"/agent/files/{cut}", raw=True)[:4] == b"\x89PNG",
          f"左上角 {wim[5, 5].tolist()}，来源任务 #{d2['task']['parent_task_id']}")

    print("\n2. 方案润色成英文客户版 → 缩成三句")
    c2 = call("POST", "/agent/conversations", {"title": "润色"})["id"]
    t1, e1 = say(c2, "润色成给酒店业主的英文客户版", "润色", [prop])
    miss = [v for v in LOCKED if v not in t1]
    check("英文客户版保留型号、20W、3000K、Ra>90、价格、数量、条件、交期", not miss and "25 days" in t1, "缺：" + "、".join(miss) if miss else e1["note"])
    check("无依据的承诺被删除并列为待核实", "最好" in t1 or "保证" in t1, re.search(r"已删除[^\n]*", t1).group(0)[:60] if re.search(r"已删除[^\n]*", t1) else "未列出")
    t2, _ = say(c2, "缩成三句")
    body = t2.split("\n\n——")[0].split("\n\n（草稿")[0]
    sents = [s for s in re.split(r"(?<=[.!?])\s+", body.strip()) if s]
    check("缩成三句后关键数值与条件不变", len(sents) == 3 and all(v in body for v in LOCKED) and "25 days" in body, f"{len(sents)} 句")

    print("\n3. 同一会话改写为 WhatsApp，刷新后继续，不自动发送")
    touches0 = call("GET", "/leads").__len__()
    t3, _ = say(c2, "把这个方案改写为 WhatsApp 回复")
    check("WhatsApp 草稿保留锁定值，并注明不会自动发送", all(v in t3 for v in ("TL-20-3K-24", "20W", "USD 18.50/pc")) and "不会自动发送" in t3, t3[:70].replace("\n", " "))
    again = call("GET", f"/agent/conversations/{c2}")
    t4, _ = say(c2, "WhatsApp 再短一点")
    check("刷新后会话完整，可以接着修改", len([m for m in again["messages"] if m["role"] == "assistant"]) == 3 and "TL-20-3K-24" in t4, f"{len(again['messages'])} 条消息")
    check("没有产生发信或客户写入", call("GET", "/leads").__len__() == touches0)

    print("\n4. 联网核对品牌最新资料")
    c4 = call("POST", "/agent/conversations", {"title": "查资料"})["id"]
    t5, e5 = say(c4, "核对 Lumeo TL-20 的最新官方产品资料", "查资料")
    cites = e5.get("citations") or []
    check("有可点击且支撑结论的出处", bool(cites) and all(c["url"].startswith("https://") for c in cites) and "20W" in t5, f"{cites[0]['url'] if cites else '无'} · {e5['note'][:50]}")
    call("POST", "/agent/dev/state", {"search_timeout": True})
    t6, e6 = say(c4, "再查一次 Lumeo TL-20 最新资料", "查资料")
    call("POST", "/agent/dev/state", {"search_timeout": False})
    check("检索失败时返回真实状态", e6["status"] == "failed" and "超时" in t6, t6[:60])

    print("\n5. 两个工作表的报价单：指定工作表 数量 × 单价 求和")
    c5 = call("POST", "/agent/conversations", {"title": "报价求和"})["id"]
    _, e7 = say(c5, "把「Quote USD」表按数量乘单价求和", "读文件", [quote])
    d7 = wait_task(e7["task_id"])
    sh = next(s for s in d7["steps"] if s["key"] == "sheet")["output_json"]
    check("使用指定工作表与币种，金额可核对", sh["sheet"] == "Quote USD" and sh["currency"] == "USD" and abs(sh["total"] - 14830.0) < 0.01,
          f"{sh['sheet']} · {sh['qty_col']} × {sh['price_col']} = {sh['currency']} {sh['total']:,.2f}（{', '.join(l['qty_cell'] + '×' + l['price_cell'] for l in sh['lines'])}）")
    rows = list(csv.reader(io.StringIO(call("GET", f"/agent/files/{sh['file_id']}", raw=True).decode("utf-8-sig"))))
    check("导出的 CSV 可以打开且合计一致", rows[-1][-1] == "14830.0", f"{len(rows)} 行")

    print("\n6. 账号隔离；原有模型路由不受影响")
    check("sales2 读不到 admin 的会话、附件和任务", call("GET", f"/agent/conversations/{conv}", user="sales2").get("_status") == 404 and
          call("GET", f"/agent/files/{cut}", user="sales2").get("_status") == 404 and call("GET", f"/agent/tasks/{d['task']['id']}", user="sales2").get("_status") == 404)
    check("sales2 的会话列表里没有 admin 的会话", all(c["id"] != conv for c in call("GET", "/agent/conversations", user="sales2")))
    tasks = call("GET", "/llm/tasks")
    check("原有任务路由（客户分析、写信、回复、指令）仍在", {t["task_key"] for t in tasks} >= {"enr", "letter", "reply", "cmd"}, "、".join(t["task_key"] for t in tasks))

    print("\n7. 画布派复合任务：关闭重开、超时取回去背图、只补跑、回传、重复投递")
    call("POST", "/agent/dev/state", {"search_timeout": True, "site_down": True})
    payload = {"goal": "去掉图片背景，查品牌官网核对型号，把卖点写成英文方案，附一段 WhatsApp 草稿", "input_file_ids": [img, spec],
               "source": {"kind": "canvas", "scene": "lead", "node": "gpt", "label": "画布 · GPT 通用 Agent"}, "idem_key": f"acc-canvas-{int(time.time())}"}
    r = call("POST", "/agent/tasks", payload)
    dup = call("POST", "/agent/tasks", payload)
    check("同一派单重复投递不建第二个任务", dup["task_id"] == r["task_id"] and dup["duplicate"], f"任务 #{r['task_id']}")
    TOK["admin"] = call("POST", "/auth/login", {"username": "admin", "password": "local-admin"})["token"]  # 关掉页面后重新登录
    dt = wait_task(r["task_id"])
    dl = {x["key"]: x for x in dt["task"]["result_json"]["deliverables"]}
    check("超时后部分完成：去背图可取回，外部核验列为待办", dt["task"]["status"] == "partial" and dl["cutout"]["status"] == "ok" and dl["verify"]["status"] == "pending",
          dt["task"]["summary"][:80])
    cut_before = dl["cutout"]["file_ids"]
    call("POST", "/agent/dev/state", {"search_timeout": False, "site_down": False})
    rr = call("POST", f"/agent/tasks/{r['task_id']}/retry")
    dt2 = wait_task(r["task_id"])
    dl2 = {x["key"]: x for x in dt2["task"]["result_json"]["deliverables"]}
    check("恢复后只补跑缺失与相关步骤，去背图不重做", dt2["task"]["status"] == "succeeded" and dl2["cutout"]["file_ids"] == cut_before and "cutout" not in rr["rerun"],
          "补跑：" + "、".join(rr["rerun"]))
    tl = [e["kind"] for e in dt2["events"]]
    check("时间线记录工具、错误、换路径与重试", all(k in tl for k in ("planned", "tool_error", "alt_path", "retry", "finished")), f"{len(tl)} 条事件")
    h = call("POST", f"/agent/tasks/{r['task_id']}/handoff", {"file_ids": dl2["cutout"]["file_ids"] + dl2["whatsapp"]["file_ids"], "note": "回传给画布节点"})
    back = call("GET", "/agent/handoffs?node=gpt")
    check("产物回传给来源节点并有记录", any(x["id"] == h["id"] for x in back), f"回传 #{h['id']}：{len(h['file_ids'])} 个文件")
    rv = call("POST", f"/agent/tasks/{r['task_id']}/revise", {"key": "whatsapp", "instruction": "更简短"})
    dt3 = call("GET", f"/agent/tasks/{r['task_id']}")
    dl3 = {x["key"]: x for x in dt3["task"]["result_json"]["deliverables"]}
    check("只修改其中一项：WhatsApp 出新版本，其他产物不变", dl3["whatsapp"]["file_ids"] != dl2["whatsapp"]["file_ids"] and dl3["proposal_en"]["file_ids"] == dl2["proposal_en"]["file_ids"]
          and dl3["cutout"]["file_ids"] == cut_before, rv.get("note", "")[:60])

    bad = [x for x in results if not x[1]]
    print(f"\n合计 {len(results)} 项，通过 {len(results) - len(bad)}，失败 {len(bad)}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
