"""Versioned fact extraction and screening score for enterprise research.

The model may propose facts, but the score is always computed here from facts that point at stored evidence.
No evidence -> the item stays "unknown" and scores 0; nothing is guessed. Weights are defaults awaiting business
calibration; the tiers below are what the tests check.

Score v1 (100):
  role 30      own website states a target role (distributor / contractor / showroom) 30 · only third-party sources say so 20
               · other lighting business (retail, manufacturer, design) 10 · unknown 0
  products 25  core commercial lines on record (track, downlight, magnetic): 3+ -> 25 · 2 -> 19 · 1 -> 12
               · only general commercial lighting 6 · unknown 0
  signals 25   best dated signal (showroom opening, finished project, distribution right, trade show, new catalogue):
               within 12 months 25 · 12-24 months 15 · undated or an old project re-posted 8 · none found 0
  market 20    verified in the target country and covering it widely (nationwide / several regions / the target city) 20
               · verified in the target country only 15 · based elsewhere but says it serves the target country 10 · unknown 0
"""
import hashlib
import re
from datetime import datetime, timezone
from typing import Any

RULE_VERSION = "screen-v1-2026-12"
OWN_TYPES = ("site_page",)  # 只有抓到的官网页面原文算「官网自述」；搜索摘要不算

ROLE_PAT = {
    "distributor": r"\b(distributors?|distribution|wholesal\w*|dealers?|importers?|authori[sz]ed (?:partner|reseller|distributor))\b",
    "contractor": r"\b(contractors?|installation|installers?|turnkey|design[- ]and[- ]build|M&E contractor|EPC)\b",
    "showroom": r"\b(showrooms?)\b",
}
OTHER_ROLE = r"\b(manufactur\w*|factory|retail store|online shop|lighting design studio)\b"
PRODUCT_PAT = {
    "track": r"\b(track (?:lights?|lighting|spotlights?|systems?)|đèn ray)\b",
    "downlight": r"\b(downlights?|recessed (?:lights?|lighting|spotlights?)|đèn âm trần)\b",
    "magnetic": r"\b(magnetic (?:track|systems?|lights?|lighting)|48\s?V (?:track|system))\b",
}
GENERAL_PRODUCT = r"\b(commercial lighting|architectural lighting|LED lighting|spotlights?|linear lights?)\b"
SIGNAL_PAT = {
    "showroom_open": r"(open\w* (?:a |our |the )?new showroom|new showroom (?:open\w*|launch\w*)|grand opening)",
    "project_done": r"(complet\w* (?:the )?(?:lighting )?(?:project|installation)|project (?:completed|handover)|handed over)",
    "distribution_right": r"(appointed (?:as )?(?:the )?(?:official |exclusive )?distributor|distribution agreement|became (?:the )?authori[sz]ed distributor)",
    "trade_show": r"(exhibit\w* at|booth (?:no\.?|number)|\bbooth [A-Z]?\d{1,4}\b|exhibitor list|visit us at)",
    "catalog": r"(new (?:product )?catalog(?:ue)? \d{4}|catalog(?:ue)? \d{4} (?:released|launched|available))",
}
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DATE_RE = re.compile(r"\b(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?(20[12]\d)\b", re.I)
COVERAGE = r"\b(nationwide|across (?:the country|vietnam|thailand|malaysia|indonesia|the philippines|singapore)|all (?:provinces|regions)|branches in)\b"
ADDRESS_RE = re.compile(r"(\d{1,4}[\w/\-]*\s+[A-Z][\w'’\- ]{2,40}(?:Street|St\.?|Road|Rd\.?|Avenue|Ave\.?|Boulevard|Blvd)\b[^.\n<]{0,70})")
DISTRICT_RE = re.compile(r"\bDistrict\s+(\d{1,2}|[A-Z][a-z]+)\b")


def _sentence(text: str, start: int, end: int) -> str:
    a = max(text.rfind(".", 0, start), text.rfind("\n", 0, start)) + 1
    b_dot = text.find(".", end)
    b = len(text) if b_dot < 0 else b_dot + 1
    return re.sub(r"\s+", " ", text[a:b]).strip()[:260]


def _date_near(text: str, start: int, end: int) -> str:
    """Event date: the first date right after the event phrase (≤40 chars), otherwise the closest date before it.
    A later 'Published …' date on the same page is therefore not mistaken for when the event happened."""
    def fmt(m: re.Match) -> str:
        mon = MONTHS.get((m.group(1) or "").lower()[:3])
        return f"{m.group(2)}-{mon:02d}" if mon else m.group(2)
    after = DATE_RE.search(text[end:end + 40])
    if after:
        return fmt(after)
    before = list(DATE_RE.finditer(text[max(0, start - 90):start]))
    return fmt(before[-1]) if before else ""


def months_ago(date_s: str, now: datetime) -> float | None:
    if not date_s:
        return None
    y, _, m = date_s.partition("-")
    try:
        d = datetime(int(y), int(m or 6), 15, tzinfo=timezone.utc)
    except ValueError:
        return None
    return (now - d).days / 30.4


def extract_facts(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rule facts. Each fact = one (kind, value) pair, kept once, with all evidence ids that support it."""
    facts: dict[tuple[str, str], dict[str, Any]] = {}

    def add(kind: str, value: str, ev: dict[str, Any], excerpt: str, **extra: Any) -> None:
        key = (kind, value)
        f = facts.setdefault(key, {"kind": kind, "value": value, "evidence": [], "excerpt": excerpt, "excerpts": {}, "own": False, **extra})
        if ev["id"] not in f["evidence"]:
            f["evidence"].append(ev["id"])
            f["excerpts"][ev["id"]] = excerpt
        f["own"] = f["own"] or ev["source_type"] in OWN_TYPES
        for k, v in extra.items():  # 同一信号保留最早发现的日期信息，不重复计分
            f.setdefault(k, v)

    for ev in evidence:
        text = f"{ev.get('title', '')}. {ev.get('body') or ev.get('excerpt') or ''}"
        for role, pat in ROLE_PAT.items():
            for m in re.finditer(pat, text, re.I):
                add("role", role, ev, _sentence(text, m.start(), m.end()))
                break
        m = re.search(OTHER_ROLE, text, re.I)
        if m:
            add("role_other", m.group(1).lower(), ev, _sentence(text, m.start(), m.end()))
        for prod, pat in PRODUCT_PAT.items():
            m = re.search(pat, text, re.I)
            if m:
                add("product", prod, ev, _sentence(text, m.start(), m.end()))
        m = re.search(GENERAL_PRODUCT, text, re.I)
        if m:
            add("product_general", "commercial", ev, _sentence(text, m.start(), m.end()))
        for sig, pat in SIGNAL_PAT.items():
            for m in re.finditer(pat, text, re.I):
                sent = _sentence(text, m.start(), m.end())
                when = _date_near(text, m.start(), m.end())
                # 同一类事件按年份合并：同一条公告出现在多个页面只算一个事实
                add("signal", f"{sig}:{when[:4] or 'undated'}", ev, sent, signal=sig, event_date=when, published_at=ev.get("published_at", ""))
        m = re.search(COVERAGE, text, re.I)
        if m:
            add("coverage", "wide", ev, _sentence(text, m.start(), m.end()))
        for m in ADDRESS_RE.finditer(text):
            addr = re.sub(r"\s+", " ", m.group(1)).strip(" ,")
            dist = DISTRICT_RE.search(addr)
            add("address", addr.lower(), ev, addr, district=dist.group(1) if dist else "")
        loc = (ev.get("located") or {}).get("country")
        if loc:
            add("country", loc, ev, "；".join(e.get("by", "") for e in (ev.get("located") or {}).get("evidence", [])) or loc)
    return list(facts.values())


def score(facts: list[dict[str, Any]], target_country: str, target_city: str, target_types: list[str], now: datetime | None = None) -> tuple[int, list[dict[str, Any]]]:
    now = now or datetime.now(timezone.utc)
    by = lambda k: [f for f in facts if f["kind"] == k]
    items: list[dict[str, Any]] = []

    roles = [f for f in by("role") if f["value"] in (target_types or list(ROLE_PAT))]
    own_roles = [f for f in roles if f["own"]]
    if own_roles:
        items.append(_item("role", 30, 30, "官网自述为目标角色：" + "、".join(sorted({_role_zh(f["value"]) for f in own_roles})), own_roles))
    elif roles:
        items.append(_item("role", 30, 20, "只有第三方来源提到其角色：" + "、".join(sorted({_role_zh(f["value"]) for f in roles})), roles))
    elif by("role_other"):
        items.append(_item("role", 30, 10, "照明相关但不是目标角色（如零售、制造）", by("role_other")))
    else:
        items.append(_item("role", 30, 0, "未知：没有找到说明其业务角色的证据", [], unknown=True))

    core = by("product")
    n = len({f["value"] for f in core})
    tier = {0: 0, 1: 12, 2: 19}.get(n, 25)
    if n:
        items.append(_item("products", 25, tier, f"有出处的核心商照产品线 {n} 类：" + "、".join(sorted(_prod_zh(f["value"]) for f in core)), core))
    elif by("product_general"):
        items.append(_item("products", 25, 6, "只提到一般商业照明，没有导轨 / 筒灯 / 磁吸等具体产品线", by("product_general")))
    else:
        items.append(_item("products", 25, 0, "未知：没有找到产品线证据", [], unknown=True))

    best, best_pts = None, 0
    for f in by("signal"):
        age = months_ago(f.get("event_date", ""), now)
        pub_age = months_ago((f.get("published_at") or "")[:7], now)
        repost = age is not None and age > 24 and pub_age is not None and pub_age <= 12
        pts = 8 if (age is None or repost) else 25 if age <= 12 else 15 if age <= 24 else 0
        f["age_months"], f["repost"] = (round(age, 1) if age is not None else None), repost
        if pts > best_pts:
            best, best_pts = f, pts
    if best:
        when = f"事件时间 {best['event_date']}" if best.get("event_date") else "未写明事件时间"
        items.append(_item("signals", 25, best_pts, f"最强信号：{_sig_zh(best['signal'])}（{when}{'，旧项目重新发布' if best.get('repost') else ''}）", [best]))
    else:
        items.append(_item("signals", 25, 0, "尚未证实：没有找到近期项目、展厅或采购相关信号", [], unknown=True))

    countries = {f["value"] for f in by("country")}
    if target_country and target_country in countries:
        wide = by("coverage") or ([f for f in facts if f["kind"] == "address" and target_city and target_city.lower() in f["value"]] if target_city else [])
        if wide:
            items.append(_item("market", 20, 20, f"所在国已证实为 {target_country}，并有覆盖范围证据", by("country") + wide))
        else:
            items.append(_item("market", 20, 15, f"所在国已证实为 {target_country}，覆盖范围未证实", by("country")))
    elif countries:
        serves = [f for f in by("coverage") if target_country and target_country.lower() in f["excerpt"].lower()]
        if serves:
            items.append(_item("market", 20, 10, f"总部在 {'、'.join(sorted(countries))}，自称服务 {target_country}", serves))
        else:
            items.append(_item("market", 20, 0, f"已证实在 {'、'.join(sorted(countries))}，与目标市场 {target_country} 不符", by("country")))
    else:
        items.append(_item("market", 20, 0, "未知：所在国家没有证据", [], unknown=True))
    return sum(i["points"] for i in items), items


def _item(key: str, mx: int, pts: int, reason: str, facts: list[dict[str, Any]], unknown: bool = False) -> dict[str, Any]:
    ev = sorted({e for f in facts for e in f["evidence"]})
    return {"key": key, "label": {"role": "客户角色", "products": "商照产品组合", "signals": "近期项目或采购信号", "market": "目标市场与服务地域"}[key],
            "max": mx, "points": pts, "reason": reason, "evidence_ids": ev, "unknown": unknown}


def _role_zh(v: str) -> str:
    return {"distributor": "经销商", "contractor": "工程承包商", "showroom": "展厅"}.get(v, v)


def _prod_zh(v: str) -> str:
    return {"track": "导轨灯", "downlight": "筒灯", "magnetic": "磁吸系统"}.get(v, v)


def _sig_zh(v: str) -> str:
    return {"showroom_open": "新展厅开业", "project_done": "完成商业项目", "distribution_right": "取得品牌分销权", "trade_show": "参加照明展", "catalog": "更新产品目录"}.get(v, v)


def input_hash(evidence: list[dict[str, Any]]) -> str:
    """Identity of the input evidence: same evidence + same rule version -> same task."""
    return hashlib.sha1("|".join(sorted(e["content_hash"] for e in evidence)).encode()).hexdigest()[:16]
