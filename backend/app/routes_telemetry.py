"""System telemetry endpoints for the bottom live status bar."""
from fastapi import APIRouter, Depends
from .auth import require_user
from .system_telemetry import collect_telemetry

router = APIRouter(prefix="/api/v1", tags=["telemetry"])


@router.get("/system/telemetry")
async def get_system_telemetry(force: int = 0, user: dict = Depends(require_user)):
    return await collect_telemetry(force_probe=bool(force))
