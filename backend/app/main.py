"""FastAPI entrypoint for Soulighting AI Workflow Center backend."""
import asyncio
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from .db import init_db, pool
from .events import register_ws, unregister_ws
from .routes_auth_llm import router as auth_llm_router
from .routes_audit import router as audit_router
from .audit_middleware import audit_middleware
from .routes_crm import router as crm_router
from .routes_discovery import router as discovery_router
from .routes_disc import router as disc_router
from .routes_rs import router as rs_router
from .routes_ga import router as ga_router
from .routes_ga_media import router as ga_media_router
from .routes_gz_bridge import router as gz_bridge_router
from .routes_ppt import router as ppt_router
from .routes_gz_quote import router as gz_quote_router
from .routes_gz_quote_sync import router as gz_quote_sync_router
from .routes_docs import router as docs_router
from .routes_erp_research import router as erp_research_router
from .routes_erp_sync import router as erp_router
from .routes_quotes import router as quotes_router
from .routes_outreach import router as outreach_router
from .routes_research import router as research_router
from .routes_user_admin import router as user_admin_router
from .routes_whatsapp import router as whatsapp_router
from .routes_account import router as account_router
from .routes_users import router as users_router
from .routes_workflows import router as workflows_router
from .routes_telemetry import router as telemetry_router
from .routes_timeline import router as timeline_router
from .routes_alerts import router as alerts_router
from .routes_mail_inbound import router as mail_inbound_router
from .routes_funnel import router as funnel_router
from .routes_orch import router as orch_router
from .routes_orch_viz import router as orch_viz_router
from .routes_sourcing import router as sourcing_router
from .routes_wf_quotes import router as wf_quotes_router
from .routes_wf_emails import router as wf_emails_router
from .routes_wf_followups import router as wf_followups_router
from .routes_wf_orders import router as wf_orders_router
from .routes_quick_quote import router as quick_quote_router
from .mail_reply import router as mail_reply_router
from .mail_inbound import ensure_schema as ensure_mail_schema
from .alerts import ensure_schema as ensure_alert_schema
from .orch_store import ensure_orch_schema
from .scheduler import scheduler_loop, stop_scheduler
from .system_telemetry import record_gz_bridge
from .viewer_guard import guard as viewer_guard


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    ensure_alert_schema()
    ensure_mail_schema()
    ensure_orch_schema()
    sched_task = asyncio.create_task(scheduler_loop())
    try:
        yield
    finally:
        stop_scheduler()
        sched_task.cancel()
        pool.close()


app = FastAPI(title="Soulighting AI Workflow Center API", version="1.0.0", lifespan=lifespan)
app.middleware("http")(viewer_guard)  # 只读访客：统一拦截写操作
app.middleware("http")(audit_middleware)  # 全站账号操作审计（外层包裹，连同 403 拦截一并记录）


@app.middleware("http")
async def _track_gz_bridges(request, call_next):
    resp = await call_next(request)
    p = request.url.path
    if resp.status_code < 400 and (p.startswith("/api/v1/erp/") or p.startswith("/api/v1/sync/erp/")):
        ua = request.headers.get("user-agent", "")
        ip = (request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for", "").split(",")[0]).strip()
        if not ip and request.client:
            ip = request.client.host
        key = ""
        if "ArtdonGzCrmSync" in ua or "/erp/crm-outbox" in p or "/sync/erp/customers" in p:
            key = "crm"
        elif "ArtdonGzMailBridge" in ua or "/erp/outreach-outbox" in p or "/erp/mailboxes/sync" in p:
            key = "mail"
        elif "ArtdonGzQuotePush" in ua or "/erp/gz-quote" in p or "/erp/quote-catalog-sync" in p or p.startswith("/api/v1/sync/erp/"):
            key = "quote"
        if key:
            record_gz_bridge(key, ip=ip, ua=ua, path=p)
    return resp


app.include_router(telemetry_router)
app.include_router(timeline_router)
app.include_router(alerts_router)
app.include_router(mail_inbound_router)
app.include_router(funnel_router)
app.include_router(orch_router)
app.include_router(orch_viz_router)
app.include_router(mail_reply_router)

app.include_router(auth_llm_router)
app.include_router(erp_router)
app.include_router(erp_research_router)
app.include_router(quotes_router)
app.include_router(outreach_router)
app.include_router(whatsapp_router)
app.include_router(crm_router)
app.include_router(discovery_router)
app.include_router(disc_router)
app.include_router(rs_router)
app.include_router(ga_router)
app.include_router(ga_media_router)
app.include_router(ppt_router)
app.include_router(gz_quote_router)
app.include_router(gz_quote_sync_router)
app.include_router(gz_bridge_router)
app.include_router(sourcing_router)
app.include_router(wf_quotes_router)
app.include_router(wf_emails_router)
app.include_router(wf_followups_router)
app.include_router(wf_orders_router)
app.include_router(quick_quote_router)
app.include_router(research_router)
app.include_router(users_router)
app.include_router(user_admin_router)
app.include_router(account_router)
app.include_router(audit_router)
app.include_router(workflows_router)
app.include_router(docs_router)


if os.environ.get("SERVE_STATIC_DIR"):  # 仅本地开发：同一端口提供前端页面，生产环境由 nginx 提供
    from fastapi.staticfiles import StaticFiles

    @app.middleware("http")
    async def _no_cache(request, call_next):
        resp = await call_next(request)
        if not request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp


@app.websocket("/ws/events")
async def ws_events(ws: WebSocket):
    await ws.accept()
    register_ws(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        unregister_ws(ws)
    except Exception:
        unregister_ws(ws)


if os.environ.get("SERVE_STATIC_DIR"):
    app.mount("/", StaticFiles(directory=os.environ["SERVE_STATIC_DIR"], html=True), name="static")
