"""告警设置接口（需要「模型与系统配置」权限）：通道与规则、逐个通道测试、立即检查、最近告警记录。

通道按主备顺序：WhatsApp 官方 Cloud API → WhatsApp CallMeBot → 群机器人 Webhook。
CallMeBot 的 apikey 和 Webhook 地址只保存在服务器，接口只回传末尾 4 位。
"""
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import alert_channels as ch
from . import alerts
from .auth import require_perm
from .db import pool

router = APIRouter(prefix="/api/v1/alerts", tags=["alerts"])
ADMIN = require_perm("can_manage_llm")


class AlertConfigReq(BaseModel):
    enabled: bool | None = None
    wa_to: str | None = None
    wa_template: str | None = None
    wa_lang: str | None = None
    cmb_phone: str | None = None
    cmb_apikey: str | None = None
    clear_cmb: bool = False
    webhook_url: str | None = None
    clear_webhook: bool = False
    digest_hour: int | None = None
    rules: dict[str, bool] | None = None


def _wa_conn() -> dict[str, Any]:
    try:
        from .whatsapp_service import get_wa_config
        w = get_wa_config(False)
        return {"connected": bool(w.get("enabled") and w.get("phone_number_id") and w.get("has_access_token")), "display_phone": w.get("display_phone", "")}
    except Exception:
        return {"connected": False, "display_phone": ""}


def _public(cfg: dict[str, Any]) -> dict[str, Any]:
    wa, ready = _wa_conn(), ch.configured(cfg)
    wa_nums, cmb_nums = ch.phones(cfg.get("wa_to", "")), ch.phones(cfg.get("cmb_phone", ""))
    chans = [
        {"key": "whatsapp", "label": ch.CHANNEL_LABEL["whatsapp"], "ready": "whatsapp" in ready,
         "detail": ("系统还没连接 WhatsApp Cloud API" if not wa["connected"] else "还没填写接收号码" if not wa_nums
                    else f"发给 {len(wa_nums)} 个号码 · " + (f"模板 {cfg.get('wa_template')}（{cfg.get('wa_lang') or 'zh_CN'}）" if cfg.get("wa_template") else "未配置模板（只能在 24 小时会话窗口内送达）"))},
        {"key": "callmebot", "label": ch.CHANNEL_LABEL["callmebot"], "ready": "callmebot" in ready,
         "detail": f"发给 +{cmb_nums[0]} · apikey {ch.mask(cfg.get('cmb_apikey', ''))}" if "callmebot" in ready else "还没填写号码和 apikey"},
        {"key": "webhook", "label": ch.CHANNEL_LABEL["webhook"], "ready": "webhook" in ready,
         "detail": ch.mask(cfg.get("webhook_url", "")) if "webhook" in ready else "未使用（可选）"},
    ]
    return {"enabled": bool(cfg.get("enabled")), "channels": chans, "order": ready, "wa": wa,
            "wa_to": cfg.get("wa_to", ""), "wa_template": cfg.get("wa_template", ""), "wa_lang": cfg.get("wa_lang") or "zh_CN",
            "cmb_phone": cfg.get("cmb_phone", ""), "cmb_apikey_set": bool(cfg.get("cmb_apikey")), "webhook_set": bool(cfg.get("webhook_url")),
            "digest_hour": cfg.get("digest_hour", 9), "updated_by": cfg.get("updated_by", ""), "updated_at": cfg.get("updated_at"),
            "rules": alerts.rule_status()}


@router.get("/config")
def get_config(user: dict = Depends(ADMIN)):
    return _public(alerts.load_config())


@router.put("/config")
def put_config(req: AlertConfigReq, user: dict = Depends(ADMIN)):
    cfg = dict(alerts.load_config())
    for k in ("wa_to", "wa_template", "cmb_phone"):
        v = getattr(req, k)
        if v is not None:
            cfg[k] = v.strip()[:300]
    if req.wa_lang is not None:
        cfg["wa_lang"] = req.wa_lang.strip()[:12] or "zh_CN"
    if req.clear_cmb:
        cfg["cmb_apikey"] = ""
    elif req.cmb_apikey and req.cmb_apikey.strip():
        cfg["cmb_apikey"] = req.cmb_apikey.strip()[:80]
    if req.clear_webhook:
        cfg["webhook_url"] = ""
    elif req.webhook_url and req.webhook_url.strip():
        if not ch.valid_url(req.webhook_url.strip()):
            raise HTTPException(status_code=400, detail="Webhook 地址必须以 https:// 开头")
        cfg["webhook_url"] = req.webhook_url.strip()
    if req.wa_to is not None and req.wa_to.strip() and not ch.phones(req.wa_to):
        raise HTTPException(status_code=400, detail="WhatsApp 接收号码无效：需要带国家区号，例如 +60123456789")
    if req.cmb_phone is not None and req.cmb_phone.strip() and not ch.phones(req.cmb_phone):
        raise HTTPException(status_code=400, detail="CallMeBot 号码无效：需要带国家区号，例如 +60123456789")
    enabled = cfg.get("enabled") if req.enabled is None else req.enabled
    if enabled and not ch.configured(cfg):
        raise HTTPException(status_code=400, detail="请先配置至少一个可用的通道（WhatsApp 官方、CallMeBot 或 Webhook）再开启告警")
    hour = cfg.get("digest_hour", 9) if req.digest_hour is None else req.digest_hour
    if hour not in range(-1, 24):
        raise HTTPException(status_code=400, detail="每日摘要时间无效")
    rules = dict(cfg.get("rules_json") or {})
    valid = set(alerts.RULE_KEYS) | {r[0] for r in alerts.EXTRA_RULES}
    rules.update({k: bool(v) for k, v in (req.rules or {}).items() if k in valid})
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE ops_alert_config SET enabled=%s, webhook_url=%s, wa_to=%s, wa_template=%s, wa_lang=%s, cmb_phone=%s, cmb_apikey=%s,
                           digest_hour=%s, rules_json=%s::jsonb, updated_by=%s, updated_at=NOW() WHERE id=1""",
                        (bool(enabled), cfg.get("webhook_url", ""), cfg.get("wa_to", ""), cfg.get("wa_template", ""), cfg.get("wa_lang") or "zh_CN",
                         cfg.get("cmb_phone", ""), cfg.get("cmb_apikey", ""), hour, json.dumps(rules), str(user.get("sub", ""))))
        conn.commit()
    return _public(alerts.load_config())


@router.post("/test")
def send_test(user: dict = Depends(ADMIN)):
    """每个已配置的通道各发一条，分别返回结果，方便确认主备通道都能送达。"""
    cfg = alerts.load_config()
    chans = ch.configured(cfg)
    if not chans:
        raise HTTPException(status_code=400, detail="还没有配置任何通道")
    results = []
    for c in chans:
        lines = [f"这是一条测试消息（{ch.CHANNEL_LABEL[c]}），由 {user.get('sub', '')} 在系统后台发送。", "收到它说明这个告警通道是通的。", "[打开系统后台](https://raxlio.com/#adm/system)"]
        ok, err = ch.send_via(cfg, c, "告警通道测试", lines, "info")
        alerts.record("test", "test", "info", f"告警通道测试 · {ch.CHANNEL_LABEL[c]}", f"by {user.get('sub', '')}", ok, err, c)
        results.append({"channel": c, "label": ch.CHANNEL_LABEL[c], "ok": ok, "error": err})
    return {"ok": all(r["ok"] for r in results), "results": results}


@router.post("/check-now")
def check_now(user: dict = Depends(ADMIN)):
    if not alerts.load_config().get("enabled"):
        raise HTTPException(status_code=400, detail="告警还没有开启")
    return {"sent": alerts.tick_sync(force=True), "rules": alerts.rule_status()}


@router.get("/events")
def list_events(limit: int = 30, user: dict = Depends(ADMIN)):
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, source, key, kind, level, title, detail, sent_ok, error, channel, created_at FROM ops_alert_events ORDER BY id DESC LIMIT %s", (max(1, min(limit, 100)),))
        return cur.fetchall()
