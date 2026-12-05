"""Workflow event persistence, Redis pub/sub, and WebSocket broadcast."""
import json
from typing import Any
from fastapi import WebSocket
import redis
from .config import settings
from .db import pool

_redis_client: redis.Redis | None = None
_ws_clients: set[WebSocket] = set()


def get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


def register_ws(ws: WebSocket) -> None:
    _ws_clients.add(ws)


def unregister_ws(ws: WebSocket) -> None:
    _ws_clients.discard(ws)


async def emit_event(
    scene: str,
    entity_type: str,
    entity_id: Any,
    event_type: str,
    message: str,
    payload: dict | None = None,
) -> dict:
    data = payload or {}
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO workflow_events (scene, entity_type, entity_id, event_type, message, payload_json)
                   VALUES (%s, %s, %s, %s, %s, %s::jsonb)
                   RETURNING id, scene, entity_type, entity_id, event_type, message, created_at""",
                (scene, entity_type, str(entity_id), event_type, message, json.dumps(data, ensure_ascii=False)),
            )
            row = cur.fetchone()
        conn.commit()
    event_obj = {
        "id": row["id"],
        "scene": row["scene"],
        "entity_type": row["entity_type"],
        "entity_id": row["entity_id"],
        "event_type": row["event_type"],
        "message": row["message"],
        "payload": data,
        "created_at": row["created_at"].isoformat(),
    }
    raw = json.dumps(event_obj, ensure_ascii=False)
    try:
        get_redis().publish("sl:events", raw)
    except Exception:
        pass
    stale: list[WebSocket] = []
    for ws in list(_ws_clients):
        try:
            await ws.send_text(raw)
        except Exception:
            stale.append(ws)
    for ws in stale:
        _ws_clients.discard(ws)
    return event_obj
