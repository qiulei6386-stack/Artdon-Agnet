"""告警设置接口（需要「模型与系统配置」权限）：读取/保存 Webhook 与规则、发送测试、立即检查、最近告警记录。

Webhook 完整地址只保存在服务器，接口只回传服务商和末尾 4 位。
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
    webhook_url: str | None = None
    clear_webhook: bool = False
    digest_hour: int | None = None
    rules: dict[str, bool] | None = None


def _public(cfg: dict[str, Any]) -> dict[str, Any]:
    url = cfg.get("webhook_url") or ""
    c = ch.channel_of(url)
    return {"enabled": bool(cfg.get("enabled")), "webhook_set": bool(url), "webhook_hint": ch.mask(url), "channel": c,
            "channel_label": ch.CHANNEL_LABEL.get(c, c), "digest_hour": cfg.get("digest_hour", 9),
            "updated_by": cfg.get("updated_by", ""), "updated_at": cfg.get("updated_at"), "rules": alerts.rule_status()}


@router.get("/config")
def get_config(user: dict = Depends(ADMIN)):
    return _public(alerts.load_config())


@router.put("/config")
def put_config(req: AlertConfigReq, user: dict = Depends(ADMIN)):
    cfg = alerts.load_config()
    url = cfg.get("webhook_url") or ""
    if req.clear_webhook:
        url = ""
    elif req.webhook_url is not None and req.webhook_url.strip():
        url = req.webhook_url.strip()
        if not ch.valid_url(url):
            raise HTTPException(status_code=400, detail="Webhook 地址必须以 https:// 开头")
    enabled = cfg.get("enabled") if req.enabled is None else req.enabled
    if enabled and not url:
        raise HTTPException(status_code=400, detail="请先填写 Webhook 地址再开启告警")
    hour = cfg.get("digest_hour", 9) if req.digest_hour is None else req.digest_hour
    if hour not in range(-1, 24):
        raise HTTPException(status_code=400, detail="每日摘要时间无效")
    rules = dict(cfg.get("rules_json") or {})
    for k, v in (req.rules or {}).items():
        if k in alerts.RULE_KEYS or k in [r[0] for r in alerts.EXTRA_RULES]:
            rules[k] = bool(v)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE ops_alert_config SET enabled=%s, webhook_url=%s, digest_hour=%s, rules_json=%s::jsonb,
                           updated_by=%s, updated_at=NOW() WHERE id=1""", (bool(enabled), url, hour, json.dumps(rules), str(user.get("sub", ""))))
        conn.commit()
    return _public(alerts.load_config())


@router.post("/test")
def send_test(user: dict = Depends(ADMIN)):
    cfg = alerts.load_config()
    if not cfg.get("webhook_url"):
        raise HTTPException(status_code=400, detail="还没有填写 Webhook 地址")
    ok, err = ch.send(cfg["webhook_url"], "告警通道测试", [f"> 这是一条测试消息，由 {user.get('sub', '')} 在系统后台发送。", "收到它说明告警通道是通的。", "[打开系统后台](https://raxlio.com/#adm/system)"], "info")
    alerts.record("test", "test", "info", "告警通道测试", f"by {user.get('sub', '')}", ok, err)
    return {"ok": ok, "error": err}


@router.post("/check-now")
def check_now(user: dict = Depends(ADMIN)):
    cfg = alerts.load_config()
    if not cfg.get("enabled"):
        raise HTTPException(status_code=400, detail="告警还没有开启")
    return {"sent": alerts.tick_sync(force=True), "rules": alerts.rule_status()}


@router.get("/events")
def list_events(limit: int = 30, user: dict = Depends(ADMIN)):
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, source, key, kind, level, title, detail, sent_ok, error, created_at FROM ops_alert_events ORDER BY id DESC LIMIT %s", (max(1, min(limit, 100)),))
        return cur.fetchall()
