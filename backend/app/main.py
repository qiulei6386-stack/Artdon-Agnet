"""FastAPI entrypoint for Soulighting AI Workflow Center backend."""
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from .db import init_db, pool
from .events import register_ws, unregister_ws
from .routes_auth_llm import router as auth_llm_router
from .routes_crm import router as crm_router
from .routes_discovery import router as discovery_router
from .routes_docs import router as docs_router
from .routes_erp_sync import router as erp_router
from .routes_quotes import router as quotes_router
from .routes_research import router as research_router
from .scheduler import scheduler_loop, stop_scheduler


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

app.include_router(auth_llm_router)
app.include_router(erp_router)
app.include_router(quotes_router)
app.include_router(crm_router)
app.include_router(discovery_router)
app.include_router(research_router)
app.include_router(docs_router)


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
