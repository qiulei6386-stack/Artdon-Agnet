"""Search configuration: defaults, validation, legacy-plan migration and per-channel query building."""
import copy
from typing import Any

CUSTOMER_TYPES = {
    "distributor": ("灯具经销商", "distributor wholesaler"),
    "contractor": ("工程承包商", "project contractor installer"),
    "showroom": ("展厅", "showroom"),
}
WEB_SOURCES = {
    "company_site": "公司官网",
    "trade_show": "展会名录",
    "association": "行业协会",
    "directory": "经销商名录",
}
LANGS = {"en": "English", "vi": "Tiếng Việt", "th": "ไทย", "id": "Bahasa Indonesia", "ms": "Bahasa Melayu", "zh": "中文", "tl": "Filipino"}

# 保留原有 6 个东南亚选项，作为内置市场预设的起点
SEA_MARKETS = [
    ("越南 · 胡志明市", "Vietnam", "Ho Chi Minh City", "Asia/Ho_Chi_Minh", "vi", "đèn chiếu sáng thương mại, đèn ray, đèn rọi"),
    ("泰国 · 曼谷", "Thailand", "Bangkok", "Asia/Bangkok", "th", "โคมไฟส่องสว่างเชิงพาณิชย์, ไฟราง"),
    ("新加坡", "Singapore", "Singapore", "Asia/Singapore", "en", ""),
    ("马来西亚 · 吉隆坡", "Malaysia", "Kuala Lumpur", "Asia/Kuala_Lumpur", "ms", "lampu komersial, lampu trek"),
    ("印尼 · 雅加达", "Indonesia", "Jakarta", "Asia/Jakarta", "id", "lampu komersial, lampu sorot rel"),
    ("菲律宾 · 马尼拉", "Philippines", "Manila", "Asia/Manila", "en", ""),
]

DEFAULT_CONFIG: dict[str, Any] = {
    "market": {"country": "Vietnam", "city": "Ho Chi Minh City", "timezone": "Asia/Ho_Chi_Minh"},
    "search_lang": "en",
    "customer_types": ["distributor", "contractor", "showroom"],
    "product_terms": "commercial lighting, track spotlight, downlight",
    "local_synonyms": "",
    "exclude_terms": "residential, solar street light",
    "channels": {
        "web": {"enabled": True, "sources": ["company_site"]},
        "linkedin": {"enabled": False, "modes": ["web_search"]},
        "youtube": {"enabled": False},
    },
    "target_new": 5,
    "per_channel_limit": 2,
    "sample": "",
}


def _clean_terms(text: Any) -> str:
    parts = [p.strip() for p in str(text or "").replace("，", ",").replace("、", ",").split(",")]
    return ", ".join(p for p in parts if p)


def normalize(cfg: dict[str, Any] | None) -> dict[str, Any]:
    """Fill defaults and clamp values; raises ValueError with a user-facing message."""
    src = cfg or {}
    out = copy.deepcopy(DEFAULT_CONFIG)
    m = src.get("market") or {}
    out["market"] = {
        "country": str(m.get("country") or "").strip(),
        "city": str(m.get("city") or "").strip(),
        "timezone": str(m.get("timezone") or "UTC").strip(),
    }
    if not out["market"]["country"]:
        raise ValueError("请填写要搜索的国家")
    out["search_lang"] = src.get("search_lang") if src.get("search_lang") in LANGS else "en"
    types = [t for t in (src.get("customer_types") or []) if t in CUSTOMER_TYPES]
    if not types:
        raise ValueError("至少选择一种目标客户类型")
    out["customer_types"] = types
    out["product_terms"] = _clean_terms(src.get("product_terms"))
    if not out["product_terms"]:
        raise ValueError("请填写产品词")
    out["local_synonyms"] = _clean_terms(src.get("local_synonyms"))
    out["exclude_terms"] = _clean_terms(src.get("exclude_terms"))
    ch = src.get("channels") or {}
    web = ch.get("web") or {}
    li = ch.get("linkedin") or {}
    yt = ch.get("youtube") or {}
    out["channels"] = {
        "web": {"enabled": bool(web.get("enabled")), "sources": [s for s in (web.get("sources") or ["company_site"]) if s in WEB_SOURCES] or ["company_site"]},
        "linkedin": {"enabled": bool(li.get("enabled")), "modes": [x for x in (li.get("modes") or ["web_search"]) if x in ("web_search", "manual_import")] or ["web_search"]},
        "youtube": {"enabled": bool(yt.get("enabled"))},
    }
    if not any(v["enabled"] for v in out["channels"].values()):
        raise ValueError("至少选择一个渠道")
    out["target_new"] = max(1, min(30, int(src.get("target_new") or 5)))
    out["per_channel_limit"] = max(1, min(5, int(src.get("per_channel_limit") or 2)))
    out["sample"] = str(src.get("sample") or "")
    return out


def merge(base: dict[str, Any], overrides: dict[str, Any] | None) -> dict[str, Any]:
    """Shallow-merge one level deep (market / channels), used for '临时改关键词立即搜索'."""
    out = copy.deepcopy(base)
    for k, v in (overrides or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            for k2, v2 in v.items():
                if isinstance(v2, dict) and isinstance(out[k].get(k2), dict):
                    out[k][k2] = {**out[k][k2], **v2}
                else:
                    out[k][k2] = v2
        else:
            out[k] = v
    return out


def from_legacy_campaign(row: dict[str, Any]) -> dict[str, Any]:
    """Old plans only had country / city / keywords / max_results / UTC hour: keep them exactly."""
    return {
        "market": {"country": row.get("country") or "", "city": row.get("city") or "", "timezone": "UTC"},
        "search_lang": "en",
        "customer_types": list(CUSTOMER_TYPES),
        "product_terms": row.get("keywords") or "",
        "local_synonyms": "",
        "exclude_terms": "",
        "channels": {"web": {"enabled": True, "sources": ["company_site"]}, "linkedin": {"enabled": False, "modes": ["web_search"]}, "youtube": {"enabled": False}},
        "target_new": int(row.get("max_results") or 5),
        "per_channel_limit": 1,
        "sample": "",
        "legacy_migrated": True,
    }


def legacy_rule(row: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "daily", "time": f"{int(row.get('schedule_hour_utc') or 0) % 24:02d}:00", "timezone": "UTC"}


def location_text(cfg: dict[str, Any]) -> str:
    m = cfg["market"]
    return f"{m['city']}, {m['country']}" if m.get("city") else f"{m['country']}（全国）"


def user_terms(cfg: dict[str, Any]) -> str:
    """What the user typed, recorded verbatim with the run."""
    bits = [cfg["product_terms"]]
    if cfg.get("local_synonyms"):
        bits.append(cfg["local_synonyms"])
    if cfg.get("exclude_terms"):
        bits.append("排除：" + cfg["exclude_terms"])
    return " | ".join(bits)


def queries_for(cfg: dict[str, Any], channel: str, source: str = "") -> list[str]:
    """The concrete queries sent to a service, limited by per_channel_limit."""
    m = cfg["market"]
    place = m["city"] or m["country"]
    country = m["country"]
    types = [CUSTOMER_TYPES[t][1] for t in cfg["customer_types"]]
    products = [p for p in cfg["product_terms"].split(", ") if p]
    local = [p for p in cfg.get("local_synonyms", "").split(", ") if p]
    excl = " ".join(f"-{w.replace(' ', '-')}" for w in cfg.get("exclude_terms", "").split(", ") if w)
    qs: list[str] = []
    if channel == "web":
        suffix = {"company_site": "", "trade_show": " exhibitor list", "association": " association member", "directory": " dealer directory"}[source or "company_site"]
        for t in types:
            qs.append(f"{products[0]} {t} {place}{suffix} {excl}".strip())
        if local:
            qs.append(f"{local[0]} {place}{suffix}".strip())
    elif channel == "linkedin":
        for t in types:
            qs.append(f"site:linkedin.com/company {products[0]} {t} {country}")
    elif channel == "youtube":
        for p in products[:2]:
            qs.append(f"{p} {place}")
        if local:
            qs.append(f"{local[0]} {place}")
    return qs[: cfg["per_channel_limit"]]


def summary_lines(cfg: dict[str, Any]) -> list[str]:
    """Human-readable summary shown before a run starts (and frozen with it)."""
    ch = cfg["channels"]
    chans = []
    if ch["web"]["enabled"]:
        chans.append("网页（" + "、".join(WEB_SOURCES[s] for s in ch["web"]["sources"]) + "）")
    if ch["linkedin"]["enabled"]:
        chans.append("LinkedIn（网页检索 · 企业页）")
    if ch["youtube"]["enabled"]:
        chans.append("YouTube（Data API）")
    return [
        f"目标市场：{location_text(cfg)} · 时区 {cfg['market']['timezone']}",
        f"客户类型：{'、'.join(CUSTOMER_TYPES[t][0] for t in cfg['customer_types'])}",
        f"产品词：{cfg['product_terms']}" + (f" · 本地同义词：{cfg['local_synonyms']}" if cfg.get("local_synonyms") else ""),
        f"排除词：{cfg['exclude_terms'] or '无'} · 搜索语言：{LANGS[cfg['search_lang']]}",
        f"渠道：{'、'.join(chans)}",
        f"每次新增上限 {cfg['target_new']} 家 · 每渠道最多 {cfg['per_channel_limit']} 条查询",
    ] + ([f"本地测试样例：{cfg['sample']}（不访问外部服务）"] if cfg.get("sample") else [])
