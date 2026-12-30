"""Per-account country scope normalization, catalog merging, SQL variant expansion, and HTTP 403 guards."""
from __future__ import annotations

from typing import Any
from fastapi import HTTPException

# (ISO-2, 中文名, 英文名, 额外别名)
COUNTRY_DEFS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("TH", "泰国", "Thailand", ("thailand", "tha", "暹罗")),
    ("KR", "韩国", "South Korea", ("korea", "republic of korea", "s. korea", "kor", "韓國", "南韩")),
    ("SA", "沙特阿拉伯", "Saudi Arabia", ("沙特", "ksa", "kingdom of saudi arabia", "sau", "saudi")),
    ("EG", "埃及", "Egypt", ("egy", "arab republic of egypt")),
    ("VN", "越南", "Vietnam", ("viet nam", "vnm")),
    ("SG", "新加坡", "Singapore", ("sgp",)),
    ("MY", "马来西亚", "Malaysia", ("大马", "mys")),
    ("MA", "摩洛哥", "Morocco", ("mar",)),
    ("TN", "突尼斯", "Tunisia", ("tun",)),
    ("AE", "阿联酋", "United Arab Emirates", ("uae", "dubai", "abu dhabi", "are", "阿拉伯联合酋长国", "迪拜")),
    ("ID", "印度尼西亚", "Indonesia", ("印尼", "idn")),
    ("PH", "菲律宾", "Philippines", ("phl",)),
    ("IN", "印度", "India", ("ind",)),
    ("JP", "日本", "Japan", ("jpn",)),
    ("QA", "卡塔尔", "Qatar", ("qat",)),
    ("KW", "科威特", "Kuwait", ("kwt",)),
    ("OM", "阿曼", "Oman", ("omn",)),
    ("BH", "巴林", "Bahrain", ("bhr",)),
    ("GB", "英国", "United Kingdom", ("uk", "britain", "great britain", "england", "gbr")),
    ("DE", "德国", "Germany", ("deu", "deutschland")),
    ("FR", "法国", "France", ("fra",)),
    ("IT", "意大利", "Italy", ("ita", "italia")),
    ("ES", "西班牙", "Spain", ("esp", "espana")),
    ("NL", "荷兰", "Netherlands", ("holland", "nld")),
    ("BE", "比利时", "Belgium", ("bel",)),
    ("CH", "瑞士", "Switzerland", ("che",)),
    ("PL", "波兰", "Poland", ("pol",)),
    ("TR", "土耳其", "Turkey", ("turkiye", "türkiye", "tur")),
    ("US", "美国", "United States", ("usa", "united states of america", "u.s.", "u.s.a.")),
    ("CA", "加拿大", "Canada", ("can",)),
    ("AU", "澳大利亚", "Australia", ("澳洲", "aus")),
    ("NZ", "新西兰", "New Zealand", ("nzl",)),
    ("BR", "巴西", "Brazil", ("bra",)),
    ("MX", "墨西哥", "Mexico", ("mex",)),
    ("ZA", "南非", "South Africa", ("zaf",)),
    ("KE", "肯尼亚", "Kenya", ("ken",)),
    ("TZ", "坦桑尼亚", "Tanzania", ("tza",)),
    ("GH", "加纳", "Ghana", ("gha",)),
    ("CI", "科特迪瓦", "Côte d'Ivoire", ("cote d'ivoire", "cote divoire", "ivory coast", "civ", "象牙海岸")),
    ("DZ", "阿尔及利亚", "Algeria", ("dza", "algérie", "algerie")),
    ("NG", "尼日利亚", "Nigeria", ("nga",)),
    ("SN", "塞内加尔", "Senegal", ("sen", "sénégal")),
    ("MU", "毛里求斯", "Mauritius", ("mus", "île maurice")),
    ("CN", "中国", "China", ("prc", "chn", "中国大陆")),
    ("HK", "中国香港", "Hong Kong", ("香港", "hkg")),
    ("TW", "中国台湾", "Taiwan", ("台湾", "twn")),
)

_BY_CODE: dict[str, tuple[str, str, str, tuple[str, ...]]] = {d[0]: d for d in COUNTRY_DEFS}
_ALIAS_MAP: dict[str, str] = {}
_VARIANTS_BY_CODE: dict[str, tuple[str, ...]] = {}
for _code, _zh, _en, _aliases in COUNTRY_DEFS:
    _vs: list[str] = []
    for _tok in (_code, _zh, _en, *_aliases):
        _k = _tok.strip().lower()
        if _k:
            _ALIAS_MAP[_k] = _code
            if _k not in _vs:
                _vs.append(_k)
    _VARIANTS_BY_CODE[_code] = tuple(_vs)


def normalize_country(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if not s:
        return ""
    return _ALIAS_MAP.get(s, "")


def normalize_country_list(raw: Any) -> list[str]:
    if not isinstance(raw, (list, tuple, set)):
        return []
    out: list[str] = []
    for item in raw:
        code = normalize_country(item)
        if code and code not in out:
            out.append(code)
    return out


def country_label(code_or_name: Any) -> str:
    code = normalize_country(code_or_name)
    if code and code in _BY_CODE:
        return _BY_CODE[code][1]
    return str(code_or_name or "").strip() or "未知"


def country_full_label(codes: Any) -> str:
    norm = normalize_country_list(codes)
    if not norm:
        return "全部国家（不限）"
    return "、".join(country_label(c) for c in norm)


def user_countries(user: dict[str, Any] | None) -> list[str]:
    """Return canonical ISO-2 codes restricting this user, or [] if unrestricted (super_admin or empty)."""
    if not user or user.get("role") == "super_admin":
        return []
    return normalize_country_list(user.get("allowed_countries"))


def allowed_country_variants(user: dict[str, Any] | None) -> list[str]:
    """Return lowercase SQL match variants for LOWER(TRIM(country)) = ANY(%s), or [] if unrestricted."""
    codes = user_countries(user)
    if not codes:
        return []
    out: list[str] = []
    for c in codes:
        for v in _VARIANTS_BY_CODE.get(c, (c.lower(),)):
            if v not in out:
                out.append(v)
    return out


def country_allowed(user: dict[str, Any] | None, raw_country: Any) -> bool:
    codes = user_countries(user)
    if not codes:
        return True
    return normalize_country(raw_country) in codes


def assert_country_allowed(user: dict[str, Any] | None, raw_country: Any) -> None:
    codes = user_countries(user)
    if not codes:
        return
    if normalize_country(raw_country) not in codes:
        allowed_txt = "、".join(country_label(c) for c in codes)
        target_txt = country_label(raw_country) if str(raw_country or "").strip() else "未指定国家"
        raise HTTPException(status_code=403, detail=f"国家范围受限：当前账号仅可访问【{allowed_txt}】，无权操作【{target_txt}】数据")


def filter_by_country(user: dict[str, Any] | None, rows: list[dict[str, Any]], key: str = "country") -> list[dict[str, Any]]:
    if not user_countries(user):
        return rows
    return [r for r in rows if country_allowed(user, r.get(key))]


def _fetch_country(sql: str, arg: int) -> tuple[bool, Any]:
    from .db import pool
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(sql, (arg,))
        row = cur.fetchone()
    return (row is not None, row.get("country") if row else "")


def assert_lead_allowed(user: dict[str, Any] | None, lead_id: int | None) -> None:
    if not user_countries(user) or lead_id is None:
        return
    found, ctry = _fetch_country("SELECT country FROM crm_leads WHERE id = %s", int(lead_id))
    if found:
        assert_country_allowed(user, ctry)


def assert_leads_allowed(user: dict[str, Any] | None, lead_ids: list[int] | None) -> None:
    if not user_countries(user) or not lead_ids:
        return
    from .db import pool
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, country FROM crm_leads WHERE id = ANY(%s)", ([int(x) for x in lead_ids],))
        for r in cur.fetchall():
            assert_country_allowed(user, r.get("country"))


def assert_rel_lead_allowed(user: dict[str, Any] | None, table: str, row_id: int, *, owner_fallback: bool = False) -> None:
    """Guard quote/report/task/hit rows by joining their parent lead or run country."""
    if not user_countries(user):
        return
    sql_map = {
        "research_reports": "SELECT l.country FROM research_reports x JOIN crm_leads l ON l.id = x.lead_id WHERE x.id = %s",
        "research_tasks": "SELECT l.country FROM research_tasks x JOIN crm_leads l ON l.id = x.lead_id WHERE x.id = %s",
        "discovery_hits": "SELECT r.country FROM discovery_hits x JOIN lead_discovery_runs r ON r.id = x.run_id WHERE x.id = %s",
        "lead_discovery_runs": "SELECT country FROM lead_discovery_runs WHERE id = %s",
        "lead_search_campaigns": "SELECT country FROM lead_search_campaigns WHERE id = %s",
    }
    if table in sql_map:
        found, ctry = _fetch_country(sql_map[table], int(row_id))
        if found:
            assert_country_allowed(user, ctry)
        return
    from .db import pool
    with pool.connection() as conn, conn.cursor() as cur:
        if table == "gz_quotes":
            cur.execute("SELECT g.lead_id, g.owner, l.country FROM gz_quotes g LEFT JOIN crm_leads l ON l.id = g.lead_id WHERE g.id = %s", (int(row_id),))
        else:
            cur.execute("SELECT q.lead_id, '' AS owner, l.country FROM quotes q LEFT JOIN crm_leads l ON l.id = q.lead_id WHERE q.id = %s", (int(row_id),))
        r = cur.fetchone()
    if not r:
        return
    if r.get("lead_id") is not None:
        assert_country_allowed(user, r.get("country"))
    elif owner_fallback and str(r.get("owner") or "").lower() == str((user or {}).get("sub") or "").lower():
        return
    else:
        assert_country_allowed(user, "")


def get_country_catalog() -> list[dict[str, Any]]:
    from .db import pool
    lead_cnt: dict[str, int] = {}
    camp_cnt: dict[str, int] = {}
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT country, COUNT(*) AS cnt FROM crm_leads GROUP BY country")
        for r in cur.fetchall():
            code = normalize_country(r.get("country"))
            if code:
                lead_cnt[code] = lead_cnt.get(code, 0) + int(r["cnt"] or 0)
        cur.execute("SELECT country, COUNT(*) AS cnt FROM lead_search_campaigns WHERE NOT archived GROUP BY country")
        for r in cur.fetchall():
            code = normalize_country(r.get("country"))
            if code:
                camp_cnt[code] = camp_cnt.get(code, 0) + int(r["cnt"] or 0)
    items = [
        {"code": c, "zh": zh, "en": en, "label": zh, "lead_count": lead_cnt.get(c, 0), "campaign_count": camp_cnt.get(c, 0)}
        for c, zh, en, _ in COUNTRY_DEFS
    ]
    items.sort(key=lambda x: (0 if (x["lead_count"] or x["campaign_count"]) else 1, -x["lead_count"], -x["campaign_count"]))
    return items
