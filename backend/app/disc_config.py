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
LANGS = {"en": "English", "vi": "Tiếng Việt", "th": "ไทย", "id": "Bahasa Indonesia", "ms": "Bahasa Melayu", "zh": "中文", "tl": "Filipino", "ar": "العربية", "fr": "Français"}

# 内置市场预设的起点（东南亚 + 中东/北非）
SEA_MARKETS = [
    ("越南 · 胡志明市", "Vietnam", "Ho Chi Minh City", "Asia/Ho_Chi_Minh", "vi", "đèn chiếu sáng thương mại, đèn ray, đèn rọi"),
    ("泰国 · 曼谷", "Thailand", "Bangkok", "Asia/Bangkok", "th", "โคมไฟส่องสว่างเชิงพาณิชย์, ไฟราง"),
    ("新加坡", "Singapore", "Singapore", "Asia/Singapore", "en", ""),
    ("马来西亚 · 吉隆坡", "Malaysia", "Kuala Lumpur", "Asia/Kuala_Lumpur", "ms", "lampu komersial, lampu trek"),
    ("印尼 · 雅加达", "Indonesia", "Jakarta", "Asia/Jakarta", "id", "lampu komersial, lampu sorot rel"),
    ("菲律宾 · 马尼拉", "Philippines", "Manila", "Asia/Manila", "en", ""),
    ("埃及 · 开罗", "Egypt", "Cairo", "Africa/Cairo", "en", "إضاءة تجارية, كشافات تراك لايت, داون لايت"),
    ("摩洛哥 · 卡萨布兰卡", "Morocco", "Casablanca", "Africa/Casablanca", "fr", "éclairage commercial, luminaire professionnel, spot sur rail, downlight LED"),
    ("突尼斯 · 突尼斯市", "Tunisia", "Tunis", "Africa/Tunis", "fr", "éclairage commercial, luminaire architectural, spot sur rail LED"),
    ("沙特 · 利雅得", "Saudi Arabia", "Riyadh", "Asia/Riyadh", "en", "إضاءة تجارية, إنارة معمارية, تراك لايت, داون لايت"),
    ("南非 · 约翰内斯堡/开普敦", "South Africa", "Johannesburg", "Africa/Johannesburg", "en", ""),
    ("肯尼亚 · 内罗毕/蒙巴萨", "Kenya", "Nairobi", "Africa/Nairobi", "en", ""),
    ("坦桑尼亚 · 达累斯萨拉姆", "Tanzania", "Dar es Salaam", "Africa/Dar_es_Salaam", "en", ""),
    ("加纳 · 阿克拉/库马西", "Ghana", "Accra", "Africa/Accra", "en", ""),
    ("科特迪瓦 · 阿比让", "Côte d'Ivoire", "Abidjan", "Africa/Abidjan", "fr", "éclairage commercial, luminaire architectural, spot sur rail LED, downlight"),
    ("阿尔及利亚 · 阿尔及尔/奥兰", "Algeria", "Algiers", "Africa/Algiers", "fr", "éclairage commercial, luminaire professionnel, spot sur rail, إضاءة تجارية"),
    ("尼日利亚 · 拉各斯/阿布贾", "Nigeria", "Lagos", "Africa/Lagos", "en", ""),
    ("塞内加尔 · 达喀尔", "Senegal", "Dakar", "Africa/Dakar", "fr", "éclairage commercial, luminaire architectural, spot sur rail LED"),
    ("毛里求斯 · 路易港", "Mauritius", "Port Louis", "Indian/Mauritius", "en", "éclairage commercial, luminaire hôtel, spot sur rail"),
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
        "instagram": {"enabled": False},
        "youtube": {"enabled": False},
    },
    "min_new": 5,
    "target_new": 8,
    "max_rounds": 2,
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
    ig = ch.get("instagram") or {}
    yt = ch.get("youtube") or {}
    out["channels"] = {
        "web": {"enabled": bool(web.get("enabled")), "sources": [s for s in (web.get("sources") or ["company_site"]) if s in WEB_SOURCES] or ["company_site"]},
        "linkedin": {"enabled": bool(li.get("enabled")), "modes": [x for x in (li.get("modes") or ["web_search"]) if x in ("web_search", "manual_import")] or ["web_search"]},
        "instagram": {"enabled": bool(ig.get("enabled"))},
        "youtube": {"enabled": bool(yt.get("enabled"))},
    }
    if not any(v["enabled"] for v in out["channels"].values()):
        raise ValueError("至少选择一个渠道")
    target_new = max(1, min(30, int(src.get("target_new") or 8)))
    raw_min = src.get("min_new")
    min_new = min(target_new, 5) if raw_min in (None, "") else max(0, min(target_new, int(raw_min)))
    out["min_new"] = min_new
    out["target_new"] = target_new
    out["max_rounds"] = max(1, min(5, int(src.get("max_rounds") or 2)))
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
        "channels": {"web": {"enabled": True, "sources": ["company_site"]}, "linkedin": {"enabled": False, "modes": ["web_search"]}, "instagram": {"enabled": False}, "youtube": {"enabled": False}},
        "min_new": 5,
        "target_new": max(int(row.get("max_results") or 8), 8),
        "max_rounds": 3,
        "per_channel_limit": 2,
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
    elif channel == "instagram":
        for t in types:
            qs.append(f"site:instagram.com {products[0]} {t} {place}")
        if local:
            qs.append(f"site:instagram.com {local[0]} {place}")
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
    if (ch.get("instagram") or {}).get("enabled"):
        chans.append("Instagram（公开商业主页检索）")
    if ch["youtube"]["enabled"]:
        chans.append("YouTube（Data API）")
    return [
        f"目标市场：{location_text(cfg)} · 时区 {cfg['market']['timezone']}",
        f"客户类型：{'、'.join(CUSTOMER_TYPES[t][0] for t in cfg['customer_types'])}",
        f"产品词：{cfg['product_terms']}" + (f" · 本地同义词：{cfg['local_synonyms']}" if cfg.get("local_synonyms") else ""),
        f"排除词：{cfg['exclude_terms'] or '无'} · 搜索语言：{LANGS[cfg['search_lang']]}",
        f"渠道：{'、'.join(chans)}",
        f"单次目标：最少 {cfg.get('min_new', 5)} 家 · 最多 {cfg['target_new']} 家（未达保底自动扩搜最多 {cfg.get('max_rounds', 3)} 轮）· 每渠道 {cfg['per_channel_limit']} 条查询",
    ] + ([f"本地测试样例：{cfg['sample']}（不访问外部服务）"] if cfg.get("sample") else [])


def expand_cfg_for_round(cfg: dict[str, Any], round_no: int) -> tuple[dict[str, Any], str]:
    """Return broadened (cfg, description) for supplementary discovery rounds."""
    out = copy.deepcopy(cfg)
    out["market"]["city"] = ""
    if not out.get("local_synonyms"):
        ctry = (out["market"].get("country") or "").strip().lower()
        for _, c, _, _, _, syn in SEA_MARKETS:
            if c.lower() == ctry and syn:
                out["local_synonyms"] = syn
                break
    if round_no == 2:
        out["product_terms"] = "architectural lighting, LED project lighting, commercial lighting showroom, track light supplier"
        out["per_channel_limit"] = max(2, int(out.get("per_channel_limit") or 2))
        return out, "第 2 轮补搜：放宽至全国并切换本地语/行业扩展词"
    if round_no == 3:
        out["channels"]["web"]["enabled"] = True
        out["channels"]["web"]["sources"] = ["directory", "trade_show", "association"]
        out["product_terms"] = "LED commercial lighting wholesaler, lighting contractor, hospitality retail lighting"
        out["per_channel_limit"] = max(3, int(out.get("per_channel_limit") or 2))
        return out, "第 3 轮补搜：开启经销商名录/展会/行业协会来源深挖"
    out["channels"]["web"]["enabled"] = True
    out["channels"]["web"]["sources"] = ["company_site", "directory", "trade_show"]
    out["product_terms"] = ("linear lighting, magnetic track light, recessed spotlight distributor" if round_no == 4
                            else "lighting design studio, MEP lighting supplier, interior commercial lighting")
    out["per_channel_limit"] = max(3, int(out.get("per_channel_limit") or 2))
    return out, f"第 {round_no} 轮补搜：切换细分产品词多源深挖"
