"""FastAPI entrypoint for Soulighting AI Workflow Center backend."""
import asyncio
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from .db import init_db, pool
from .events import register_ws, unregister_ws
from .routes_auth_llm import router as auth_llm_router
from .routes_crm import router as crm_router
from .routes_discovery import router as discovery_router
from .routes_disc import router as disc_router
from .routes_rs import router as rs_router
from .routes_ga import router as ga_router
from .routes_ga_media import router as ga_media_router
from .routes_ppt import router as ppt_router
from .routes_gz_quote import router as gz_quote_router
from .routes_gz_quote_sync import router as gz_quote_sync_router
from .routes_docs import router as docs_router
from .routes_erp_sync import router as erp_router
from .routes_quotes import router as quotes_router
from .routes_outreach import router as outreach_router
from .routes_research import router as research_router
from .routes_user_admin import router as user_admin_router
from .routes_whatsapp import router as whatsapp_router
from .routes_account import router as account_router
from .routes_users import router as users_router
from .routes_workflows import router as workflows_router
from .scheduler import scheduler_loop, stop_scheduler
from .viewer_guard import guard as viewer_guard


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    sched_task = asyncio.create_task(scheduler_loop())
    try:
        yield
    finally:
        stop_scheduler()
        sched_task.cancel()
        pool.close()


app = FastAPI(title="Soulighting AI Workflow Center API", version="1.0.0", lifespan=lifespan)
app.middleware("http")(viewer_guard)  # 只读访客：统一拦截写操作

app.include_router(auth_llm_router)
app.include_router(erp_router)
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
app.include_router(research_router)
app.include_router(users_router)
app.include_router(user_admin_router)
app.include_router(account_router)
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
