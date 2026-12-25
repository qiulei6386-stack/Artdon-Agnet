"""Audit log query and export endpoints (admin full query + per-user personal history)."""
from __future__ import annotations

import datetime as dt
from fastapi import APIRouter, Depends, Response
from .audit_catalog import ACTION_LABELS, CATEGORY_LABELS, MODULE_LABELS
from .audit_service import build_audit_csv, query_audit_logs, query_my_audit_logs
from .auth import require_perm, require_user

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("/meta")
def audit_meta(_user: dict = Depends(require_user)):
    return {"categories": CATEGORY_LABELS, "modules": MODULE_LABELS, "actions": ACTION_LABELS}


@router.get("/logs")
def get_audit_logs(
    actor: str = "", category: str = "", module: str = "", ok: str = "", q: str = "",
    date_from: str = "", date_to: str = "", page: int = 1, page_size: int = 40,
    _admin: dict = Depends(require_perm("can_manage_users")),
):
    return query_audit_logs(
        actor=actor, category=category, module=module, ok=ok, q=q,
        date_from=date_from, date_to=date_to, page=page, page_size=page_size,
    )


@router.get("/export")
def export_audit_logs(
    actor: str = "", category: str = "", module: str = "", ok: str = "", q: str = "",
    date_from: str = "", date_to: str = "",
    _admin: dict = Depends(require_perm("can_manage_users")),
):
    csv_text = build_audit_csv(
        actor=actor, category=category, module=module, ok=ok, q=q,
        date_from=date_from, date_to=date_to,
    )
    day = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y%m%d")
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="audit-logs-{day}.csv"'},
    )


@router.get("/my")
def get_my_audit_logs(
    category: str = "", page: int = 1, page_size: int = 20,
    user: dict = Depends(require_user),
):
    return query_my_audit_logs(user["sub"], category=category, page=page, page_size=page_size)
