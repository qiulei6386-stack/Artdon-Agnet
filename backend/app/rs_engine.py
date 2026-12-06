"""Enterprise research tasks: persistent, idempotent, resumable.

Loop: open questions -> targeted query -> align the entity -> compare evidence -> update conclusions, until the key
questions are answered, the query budget is spent, or no source is left. Each finished step is checkpointed in
done_steps, so a restart resumes where it stopped and never pays for the same query twice.
"""
import asyncio
import json
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin
import httpx
from .crawler import normalize_domain
from .events import emit_event
from .rs_rules import RULE_VERSION, extract_facts, input_hash
from .rs_store import lead_evidence, q, save_evidence, settings

ACTIVE = ("queued", "running")
_active: set[int] = set()
_sem: asyncio.Semaphore | None = None
LINK_RE = re.compile(r"<a\b[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
SECTIONS = {"about": r"about|company|profile|gioi-thieu", "products": r"product|san-pham", "projects": r"project|case|portfolio|du-an",
            "news": r"news|tin-tuc|blog|press", "contact": r"contact|lien-he"}


async def task_event(task_id: int | None, lead_id: int, kind: str, message: str, actor: str = "system", source: str = "",
                     evidence_ids: list[int] | None = None, payload: dict | None = None) -> None:
    q("""INSERT INTO research_events (task_id, lead_id, kind, actor, source, message, evidence_ids, payload_json)
         VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)""",
      (task_id, lead_id, kind, actor, source, message, json.dumps(evidence_ids or []), json.dumps(payload or {}, ensure_ascii=False, default=str)))
    try:
        await emit_event("lead", "research", task_id or lead_id, "fail" if kind in ("task_failed", "source_failed") else "run",
                         message, {"lead_id": lead_id, "task_id": task_id, "kind": kind})
    except Exception:
        pass


async def create_task(lead_id: int, trigger: str, reason: str, actor: str = "system", screening: dict | None = None, force: bool = False) -> int:
    """Auto / manual start. One active task per lead + input evidence + rule version; 'rerun' explicitly makes a new one."""
    ev = lead_evidence(lead_id)
    ihash = screening["input_hash"] if screening else input_hash(ev)
    active = q("SELECT id FROM research_tasks WHERE lead_id=%s AND status IN ('queued','running') ORDER BY id DESC LIMIT 1", (lead_id,), one=True)
    if active:
        return int(active["id"])
    if force:
        n = q("SELECT COUNT(*) AS n FROM research_tasks WHERE lead_id=%s", (lead_id,), one=True)["n"]
        key = f"{lead_id}:{ihash}:{RULE_VERSION}:rerun{n + 1}"
    else:
        key = f"{lead_id}:{ihash}:{RULE_VERSION}"
    st = settings()
    sample = next((e["sample"] for e in ev if e.get("sample")), "")
    row = q("""INSERT INTO research_tasks (lead_id, screening_id, trigger, reason, actor, input_hash, rule_version, idem_key, budget_json, sample)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s) ON CONFLICT (idem_key) WHERE idem_key IS NOT NULL DO NOTHING RETURNING id""",
            (lead_id, screening["id"] if screening else None, trigger, reason, actor, ihash, RULE_VERSION, key,
             json.dumps({"max_queries": st["max_queries"], "timeout_s": st["task_timeout_s"]}), sample), one=True)
    if not row:
        return int(q("SELECT id FROM research_tasks WHERE idem_key=%s", (key,), one=True)["id"])
    tid = int(row["id"])
    who = {"auto_threshold": "自动触发", "manual": "手动发起", "rerun": "重新背调"}.get(trigger, trigger)
    await task_event(tid, lead_id, "queued", f"{who}：{reason}；已排队", actor=actor)
    asyncio.create_task(execute(tid))
    return tid


class Budget(Exception):
    pass


class Run:
    """State of one execution (one attempt) of a task."""

    def __init__(self, task: dict[str, Any], lead: dict[str, Any]):
        self.t, self.lead, self.st = task, lead, settings()
        self.used = task["queries_used"]
        self.missing: list[dict[str, str]] = list(task["missing_json"] or [])
        from .rs_samples import research_transport
        self.transport = research_transport(bool(self.st.get("dev_slow_directory"))) if task["sample"] else None

    def spend(self) -> None:
        if self.used >= int(self.t["budget_json"].get("max_queries", 12)):
            raise Budget()
        self.used += 1
        q("UPDATE research_tasks SET queries_used=%s, heartbeat_at=NOW() WHERE id=%s", (self.used, self.t["id"]))

    async def fetch(self, url: str) -> tuple[str, str] | None:
        """GET with limited retries; returns (final_url, html) or None."""
        self.spend()
        for attempt in range(int(self.st["fetch_retries"]) + 1):
            try:
                async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, transport=self.transport,
                                             headers={"User-Agent": "Mozilla/5.0 (compatible; ArtdonResearch/1.0)"}) as c:
                    r = await c.get(url)
                if r.status_code < 400:
                    return str(r.url), r.text[:300_000]
                if r.status_code < 500:
                    return None
            except (httpx.TimeoutException, httpx.TransportError):
                pass
            await asyncio.sleep(0.4 * (attempt + 1))
        return None

    async def step(self, name: str, fn) -> None:
        if name in (self.t["done_steps"] or []):
            return
        await fn()
        self.t["done_steps"] = list(self.t["done_steps"] or []) + [name]
        q("UPDATE research_tasks SET done_steps=%s::jsonb, missing_json=%s::jsonb, heartbeat_at=NOW() WHERE id=%s",
          (json.dumps(self.t["done_steps"]), json.dumps(self.missing, ensure_ascii=False), self.t["id"]))

    def miss(self, source: str, reason: str) -> None:
        if not any(m["source"] == source for m in self.missing):
            self.missing.append({"source": source, "reason": reason})

    def ev(self, url: str, title: str, body: str, kind: str, published: str = "") -> int | None:
        return save_evidence(self.lead["id"], url, title, body, kind, "research", task_id=self.t["id"], published_at=published, sample=self.t["sample"])


def _page_text(html: str) -> tuple[str, str, str]:
    from .crawler import page_text
    title = (re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S) or [None, ""])[1].strip()[:200]
    pub = (re.search(r"article:published_time['\"]\s+content=['\"]([^'\"]+)", html) or [None, ""])[1][:10]
    return title, page_text(html)[:5000], pub


async def _site_pages(r: Run) -> None:
    dom = r.lead["domain"]
    if not dom:
        r.miss("官网", "客户没有已核验的官网域名")
        return
    home = await r.fetch(f"https://{dom}")
    if not home and not dom.startswith("www."):
        home = await r.fetch(f"https://www.{dom}")
    if not home:
        await task_event(r.t["id"], r.lead["id"], "source_failed", f"官网首页无法访问：{dom}", source="官网")
        r.miss("官网", "首页无法访问")
        return
    base, html = home
    links: dict[str, str] = {}
    for href, text in LINK_RE.findall(html):
        full = urljoin(base, href)
        if normalize_domain(full) != normalize_domain(base):
            continue
        for sec, pat in SECTIONS.items():
            if sec not in links and re.search(pat, href + " " + text, re.I):
                links[sec] = full
    for sec in ("about", "products", "projects", "news", "contact"):
        if sec not in links:
            continue
        got = await r.fetch(links[sec])
        if not got:
            await task_event(r.t["id"], r.lead["id"], "source_failed", f"官网 {sec} 页无法访问：{links[sec]}", source="官网")
            continue
        title, text, pub = _page_text(got[1])
        eid = r.ev(got[0], title, text, "site_page", pub)
        await task_event(r.t["id"], r.lead["id"], "source_hit", f"官网 {sec.title()} 页：{title}", source="官网", evidence_ids=[eid] if eid else [])


def about_company(text: str, name: str, dom: str) -> str:
    """From a multi-company page (exhibitor list, directory) keep only what concerns this company: the page header
    (event name and date), the entry that names it or its domain, and the line right after that entry."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()]
    keys = [k for k in (name.lower(), dom.replace("www.", "").lower()) if k]
    keep = [0] if parts else []
    for i, p in enumerate(parts):
        if any(k in p.lower() for k in keys):
            keep += [i, i + 1]
    return " ".join(parts[i] for i in sorted(set(keep)) if i < len(parts))


def open_questions(facts: list[dict[str, Any]]) -> list[str]:
    kinds = {f["kind"] for f in facts}
    third = any(not f["own"] and f["kind"] in ("address", "role", "signal") for f in facts)
    out = []
    if "role" not in kinds:
        out.append("业务角色")
    if "product" not in kinds:
        out.append("商照产品线")
    if not any(f["kind"] == "signal" and (f.get("age_months") is None or f.get("age_months", 99) <= 24) for f in facts):
        out.append("近期信号")
    if not third:
        out.append("第三方印证主体")
    return out


async def _gap_sources(r: Run) -> None:
    """Targeted queries in a fixed order of enabled sources; stop when questions are answered or budget/sources run out."""
    from .disc_channels import gemini_provider, youtube_key
    name = r.lead["name"]
    dom = normalize_domain(r.lead["domain"] or "")
    facts = extract_facts(lead_evidence(r.lead["id"]))
    qs = open_questions(facts)
    await task_event(r.t["id"], r.lead["id"], "questions", "待核实问题：" + ("、".join(qs) if qs else "无（证据已覆盖关键问题，仍做一次第三方核对）"))
    dirs = list(r.st.get("directories") or [])
    if r.t["sample"]:
        from .rs_samples import DIRECTORY_URLS
        dirs = dirs or DIRECTORY_URLS
    if not dirs:
        r.miss("展会 / 协会目录", "未配置公开目录网址（设置 → directories）")
    for url in dirs:
        got = await r.fetch(url)
        if not got:
            await task_event(r.t["id"], r.lead["id"], "source_failed", f"目录无法访问：{url}", source="展会目录")
            continue
        title, text, pub = _page_text(got[1])
        if dom and dom.replace("www.", "") in text.lower() or name.lower() in text.lower():
            eid = r.ev(got[0], title, about_company(text, name, dom), "trade_show", pub)
            await task_event(r.t["id"], r.lead["id"], "source_hit", f"展会目录提到该公司：{title}", source="展会目录", evidence_ids=[eid] if eid else [])
        else:
            await task_event(r.t["id"], r.lead["id"], "source_skip", f"目录未提到该公司，跳过：{title}", source="展会目录")
    key = "sample" if r.t["sample"] else youtube_key()
    if not key:
        r.miss("YouTube", "未配置 YouTube Data API Key")
    else:
        r.spend()
        try:
            async with httpx.AsyncClient(timeout=20.0, transport=r.transport) as c:
                resp = await c.get("https://www.googleapis.com/youtube/v3/search", params={"part": "snippet", "q": name, "type": "video", "maxResults": 5, "key": key})
            if resp.status_code == 403:
                r.miss("YouTube", "授权不足或配额不足（403）")
            else:
                hits = 0
                for it in resp.json().get("items") or []:
                    sn = it.get("snippet") or {}
                    desc = (sn.get("title") or "") + ". " + (sn.get("description") or "")
                    if dom and dom.replace("www.", "") in desc.lower():
                        hits += 1
                        eid = r.ev(f"https://www.youtube.com/watch?v={it['id']['videoId']}", sn.get("title", ""), desc, "youtube_video", (sn.get("publishedAt") or "")[:10])
                        await task_event(r.t["id"], r.lead["id"], "source_hit", f"YouTube 视频描述链接到官网：{sn.get('title', '')}", source="YouTube", evidence_ids=[eid] if eid else [])
                if not hits:
                    await task_event(r.t["id"], r.lead["id"], "source_skip", "YouTube 没有描述中写明该官网的视频", source="YouTube")
        except Exception as exc:
            await task_event(r.t["id"], r.lead["id"], "source_failed", f"YouTube 查询失败：{str(exc)[:120]}", source="YouTube")
    prov = gemini_provider()
    if r.t["sample"] or not (prov and prov.get("api_key")):
        r.miss("外部联网检索（Gemini + Google Search）", "服务端未配置 Gemini Key" if not (prov and prov.get("api_key")) else "本地样例不调用")
    li = q("SELECT url FROM discovery_hits WHERE lead_id=%s AND channel='linkedin' LIMIT 1", (r.lead["id"],), one=True)
    if not li:
        r.miss("LinkedIn 企业页", "搜客阶段没有发现企业页链接；系统不调用 LinkedIn 接口")
    left = open_questions(extract_facts(lead_evidence(r.lead["id"])))
    await task_event(r.t["id"], r.lead["id"], "questions", "补证后仍待核实：" + ("、".join(left) if left else "无"))


async def execute(task_id: int) -> None:
    global _sem
    if task_id in _active:
        return
    _active.add(task_id)
    try:
        if _sem is None:
            _sem = asyncio.Semaphore(int(settings()["concurrency"]))
        async with _sem:
            t = q("SELECT * FROM research_tasks WHERE id=%s", (task_id,), one=True)
            lead = q("SELECT * FROM crm_leads WHERE id=%s", (t["lead_id"],), one=True) if t else None
            if not t or not lead or t["status"] not in ACTIVE:
                return
            q("UPDATE research_tasks SET status='running', started_at=COALESCE(started_at, NOW()), heartbeat_at=NOW() WHERE id=%s", (task_id,))
            await task_event(task_id, lead["id"], "started", f"开始背调：{lead['name']}（预算 {t['budget_json'].get('max_queries')} 次查询）")
            r = Run(t, lead)
            stop = "关键问题已回答或来源已查完"
            try:
                await asyncio.wait_for(_steps(r), timeout=int(t["budget_json"].get("timeout_s", 300)))
            except Budget:
                stop = f"达到查询预算 {r.used} 次"
            except asyncio.TimeoutError:
                stop = "达到单任务超时"
            from .rs_report import publish
            await r.step("report", lambda: publish(r, stop))
            status = "partial" if r.missing or stop.startswith("达到") else "done"
            q("UPDATE research_tasks SET status=%s, stop_reason=%s, missing_json=%s::jsonb, finished_at=NOW() WHERE id=%s",
              (status, stop, json.dumps(r.missing, ensure_ascii=False), task_id))
            await task_event(task_id, lead["id"], "finished", f"背调结束（{'部分完成' if status == 'partial' else '完成'}）：{stop}"
                             + (f"；缺少：{'、'.join(m['source'] for m in r.missing)}" if r.missing else ""))
    except Exception as exc:
        q("UPDATE research_tasks SET status='failed', error=%s, finished_at=NOW() WHERE id=%s", (str(exc)[:300], task_id))
        t = q("SELECT lead_id FROM research_tasks WHERE id=%s", (task_id,), one=True)
        if t:
            await task_event(task_id, t["lead_id"], "task_failed", f"背调失败：{str(exc)[:200]}（已完成的步骤和证据已保存，可重试）")
    finally:
        _active.discard(task_id)


async def _steps(r: Run) -> None:
    ev = lead_evidence(r.lead["id"])
    await r.step("collect", lambda: task_event(r.t["id"], r.lead["id"], "collected", f"已有证据 {len(ev)} 条（来自搜客与官网核验）", evidence_ids=[e["id"] for e in ev]))
    await r.step("site", lambda: _site_pages(r))
    await r.step("gaps", lambda: _gap_sources(r))


async def retry(task_id: int, actor: str) -> int:
    t = q("SELECT * FROM research_tasks WHERE id=%s", (task_id,), one=True)
    if not t or t["status"] in ACTIVE:
        raise ValueError("任务不存在或仍在运行")
    q("UPDATE research_tasks SET status='queued', attempt=attempt+1, error='', finished_at=NULL WHERE id=%s", (task_id,))
    await task_event(task_id, t["lead_id"], "retry", f"手工重试（第 {t['attempt'] + 1} 次）：从未完成的步骤继续，已保存的证据不重复查询", actor=actor)
    asyncio.create_task(execute(task_id))
    return task_id


async def recover_after_restart() -> None:
    for t in q("SELECT id, lead_id FROM research_tasks WHERE status IN ('queued','running') ORDER BY id", many=True):
        q("UPDATE research_tasks SET status='queued' WHERE id=%s", (t["id"],))
        await task_event(t["id"], t["lead_id"], "resumed", "服务重启后恢复：跳过已完成的步骤，继续执行")
        asyncio.create_task(execute(t["id"]))


async def watchdog() -> None:
    rows = q("""SELECT id, lead_id FROM research_tasks WHERE status='running' AND heartbeat_at < NOW() - INTERVAL '15 minutes'""", many=True)
    for t in rows:
        if t["id"] not in _active:
            q("UPDATE research_tasks SET status='failed', error='超过 15 分钟没有进展', finished_at=NOW() WHERE id=%s", (t["id"],))
            await task_event(t["id"], t["lead_id"], "task_failed", "超过 15 分钟没有进展，已停止（可手工重试）")
