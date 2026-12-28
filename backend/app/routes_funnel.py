"""转化漏斗：按「这段时间找到的客户最后走到了哪一步」统计（同一批客户逐步往下看，各步可比）。

阶段：找到线索 → 完成背调 → 入库 CRM → 发出开发信 → 客户回复 → 报价 → 成交
拆分：国家、搜索渠道（客户最早被发现的那条结果的渠道）、搜索计划；另附每周趋势（按事件发生时间）与副指标。
"""
from typing import Any

from fastapi import APIRouter, Depends, Query

from .auth import require_user, require_any_perm
from .country_scope import allowed_country_variants, assert_country_allowed
from .db import pool

router = APIRouter(prefix="/api/v1", tags=["funnel"])

STAGES = [("found", "找到线索"), ("researched", "完成背调"), ("onboarded", "入库 CRM"), ("sent", "发出开发信"),
          ("replied", "客户回复"), ("quoted", "报价"), ("won", "成交")]
CHANNEL_LABEL = {"web": "网页", "linkedin": "LinkedIn", "youtube": "YouTube", "instagram": "Instagram", "": "手动 / 导入"}

COHORT = """
WITH c AS (
  SELECT l.id, COALESCE(NULLIF(l.country, ''), '未知') AS country, l.status, l.email_status,
         l.research_status = 'done' AS researched, l.in_crm AS onboarded,
         COALESCE((SELECT h.channel FROM discovery_hits h WHERE h.lead_id = l.id ORDER BY h.id LIMIT 1), '') AS channel,
         COALESCE((SELECT COALESCE(cp.name, '临时搜索') FROM discovery_hits h JOIN lead_discovery_runs r ON r.id = h.run_id
                   LEFT JOIN lead_search_campaigns cp ON cp.id = r.campaign_id WHERE h.lead_id = l.id ORDER BY h.id LIMIT 1), '手动 / 导入') AS plan,
         EXISTS (SELECT 1 FROM outreach_touches t WHERE t.lead_id = l.id AND (t.sent_at IS NOT NULL OR t.status IN ('sent', 'bounced'))) AS sent,
         (EXISTS (SELECT 1 FROM lead_messages m WHERE m.lead_id = l.id AND m.direction = 'in')
          OR EXISTS (SELECT 1 FROM whatsapp_messages w WHERE w.lead_id = l.id AND w.direction = 'in')) AS replied,
         (EXISTS (SELECT 1 FROM gz_quotes q WHERE q.lead_id = l.id) OR EXISTS (SELECT 1 FROM quotes q2 WHERE q2.lead_id = l.id)) AS quoted,
         EXISTS (SELECT 1 FROM orders o WHERE o.lead_id = l.id) AS won,
         (SELECT COUNT(*) FROM outreach_touches t WHERE t.lead_id = l.id AND t.status = 'pending_approval') AS pend_mail
  FROM crm_leads l
  WHERE (%(days)s = 0 OR l.created_at > NOW() - make_interval(days => %(days)s)) AND (%(country)s = '' OR l.country = %(country)s) AND (%(cv_all)s OR LOWER(TRIM(l.country)) = ANY(%(cv)s::text[]))
)
"""
AGG = """COUNT(*) AS found, COUNT(*) FILTER (WHERE researched) AS researched, COUNT(*) FILTER (WHERE onboarded) AS onboarded,
         COUNT(*) FILTER (WHERE sent) AS sent, COUNT(*) FILTER (WHERE replied) AS replied, COUNT(*) FILTER (WHERE quoted) AS quoted,
         COUNT(*) FILTER (WHERE won) AS won,
         COUNT(*) FILTER (WHERE researched AND onboarded) AS p_onboarded, COUNT(*) FILTER (WHERE onboarded AND sent) AS p_sent,
         COUNT(*) FILTER (WHERE sent AND replied) AS p_replied, COUNT(*) FILTER (WHERE replied AND quoted) AS p_quoted,
         COUNT(*) FILTER (WHERE quoted AND won) AS p_won, COUNT(*) FILTER (WHERE researched) AS p_researched"""


def _rate(a: int, b: int) -> float | None:
    return round(a * 100.0 / b, 1) if b else None


def _breakdown(cur, col: str, args: dict[str, Any]) -> list[dict[str, Any]]:
    cur.execute(COHORT + f"SELECT {col} AS name, {AGG} FROM c GROUP BY {col} ORDER BY found DESC, name LIMIT 30", args)
    rows = cur.fetchall()
    for r in rows:
        r["reply_rate"], r["onboard_rate"] = _rate(r["p_replied"], r["sent"]), _rate(r["onboarded"], r["found"])
        if col == "channel":
            r["name"] = CHANNEL_LABEL.get(r["name"], r["name"])
    return rows


def _weekly(cur, country: str, cv: list[str]) -> dict[str, Any]:
    cf = ("AND l.country = %(country)s" if country else "") + (" AND LOWER(TRIM(l.country)) = ANY(%(cv)s)" if cv else "")
    q = f"""
    WITH w AS (SELECT generate_series(date_trunc('week', NOW() AT TIME ZONE 'Asia/Shanghai') - INTERVAL '11 weeks',
                                      date_trunc('week', NOW() AT TIME ZONE 'Asia/Shanghai'), INTERVAL '1 week') AS wk),
    ev AS (
      SELECT 'leads' AS k, l.created_at AS ts FROM crm_leads l WHERE TRUE {cf}
      UNION ALL SELECT 'researched', l.researched_at FROM crm_leads l WHERE l.researched_at IS NOT NULL {cf}
      UNION ALL SELECT 'sent', t.sent_at FROM outreach_touches t JOIN crm_leads l ON l.id = t.lead_id WHERE t.sent_at IS NOT NULL {cf}
      UNION ALL SELECT 'replies', m.created_at FROM lead_messages m JOIN crm_leads l ON l.id = m.lead_id WHERE m.direction = 'in' {cf}
      UNION ALL SELECT 'replies', x.created_at FROM whatsapp_messages x JOIN crm_leads l ON l.id = x.lead_id WHERE x.direction = 'in' {cf}
    )
    SELECT to_char(w.wk, 'YYYY-MM-DD') AS wk,
           COUNT(*) FILTER (WHERE ev.k = 'leads') AS leads, COUNT(*) FILTER (WHERE ev.k = 'researched') AS researched,
           COUNT(*) FILTER (WHERE ev.k = 'sent') AS sent, COUNT(*) FILTER (WHERE ev.k = 'replies') AS replies
    FROM w LEFT JOIN ev ON date_trunc('week', ev.ts AT TIME ZONE 'Asia/Shanghai') = w.wk
    GROUP BY w.wk ORDER BY w.wk"""
    cur.execute(q, {"country": country, "cv": cv})
    rows = cur.fetchall()
    return {"weeks": [r["wk"] for r in rows], **{k: [int(r[k]) for r in rows] for k in ("leads", "researched", "sent", "replies")}}


@router.get("/funnel")
def get_funnel(days: int = Query(90, ge=0, le=3650), country: str = "", user: dict = Depends(require_any_perm("view_crm", "view_discovery"))):
    if country.strip():
        assert_country_allowed(user, country)
    cv = allowed_country_variants(user)
    args = {"days": days, "country": country.strip(), "cv_all": not cv, "cv": cv or [""]}
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(COHORT + f"""SELECT {AGG}, COUNT(*) FILTER (WHERE email_status = 'bounced') AS bounced,
                     COUNT(*) FILTER (WHERE status = 'opt_out') AS optout, COUNT(*) FILTER (WHERE status = 'dropped') AS dropped,
                     COUNT(*) FILTER (WHERE researched AND NOT onboarded AND status = 'pending_confirm') AS awaiting,
                     COALESCE(SUM(pend_mail), 0) AS pend_mail FROM c""", args)
        tot = cur.fetchone()
        # 转化率 = 上一步的客户里走到这一步的比例（不会超过 100%）；跳过上一步直接到这一步的单独标出
        stages, prev = [], None
        for k, label in STAGES:
            n, both = int(tot[k]), int(tot.get("p_" + k, tot[k]))
            stages.append({"key": k, "label": label, "n": n, "from_prev": _rate(both, prev) if prev is not None else None,
                           "skipped": max(0, n - both) if prev is not None else 0, "from_top": _rate(n, int(tot["found"]))})
            prev = n
        by = {"country": _breakdown(cur, "country", args), "channel": _breakdown(cur, "channel", args), "plan": _breakdown(cur, "plan", args)}
        weekly = _weekly(cur, args["country"], cv)
        if cv:
            cur.execute("SELECT COALESCE(NULLIF(country, ''), '未知') AS c, COUNT(*) AS n FROM crm_leads WHERE LOWER(TRIM(country)) = ANY(%s) GROUP BY 1 ORDER BY 2 DESC", (cv,))
        else:
            cur.execute("SELECT COALESCE(NULLIF(country, ''), '未知') AS c, COUNT(*) AS n FROM crm_leads GROUP BY 1 ORDER BY 2 DESC")
        countries = [r["c"] for r in cur.fetchall()]
    return {"days": days, "country": args["country"], "stages": stages, "by": by, "weekly": weekly, "countries": countries,
            "side": {"bounced": int(tot["bounced"]), "optout": int(tot["optout"]), "dropped": int(tot["dropped"]),
                     "awaiting": int(tot["awaiting"]), "pend_mail": int(tot["pend_mail"]),
                     "reply_rate": _rate(int(tot["p_replied"]), int(tot["sent"]))}}
