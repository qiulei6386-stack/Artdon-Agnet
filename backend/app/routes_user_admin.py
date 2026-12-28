"""Admin per-account user management, direct permission matrix, 2FA policy, audit logs, and ERP account sync."""
import json
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from .audit_service import compute_diff, format_diff_summary
from .auth import hash_password, require_perm, require_sync_token
from .auth_security import ALL_PERMS, ROLE_PERMS, effective_perms, log_audit, must_use_2fa
from .country_scope import country_full_label, normalize_country_list
from .db import pool
from .rbac_catalog import PRIVILEGED_PERMS, perm_display_name
from .routes_users import USER_RE, req_ip

router = APIRouter(prefix="/api/v1", tags=["user-admin"])


class UserCreateReq(BaseModel):
    username: str
    password: str
    display_name: str = ""
    email: str = ""
    role: str = "member"
    require_2fa: bool = False
    permissions: dict[str, bool] = {}
    allowed_countries: list[str] = []


class UserPatchReq(BaseModel):
    display_name: str | None = None
    email: str | None = None
    role: str | None = None
    status: str | None = None
    require_2fa: bool | None = None
    permissions: dict[str, bool | None] | None = None
    allowed_countries: list[str] | None = None
    force_logout: bool = False


class MatrixSaveReq(BaseModel):
    users: dict[str, dict[str, bool]] = {}
    countries: dict[str, list[str]] = {}


class ErpUserItem(BaseModel):
    gz_user_id: int
    username: str
    display_name: str = ""
    email: str = ""
    dept: str = ""
    role_hint: str = "member"
    active: bool = True


class ErpUserSyncReq(BaseModel):
    users: list[ErpUserItem]


def _perm_diffs(old_map: dict[str, bool], new_map: dict[str, bool]) -> list[dict]:
    diffs = []
    for k in ALL_PERMS:
        ov, nv = bool(old_map.get(k)), bool(new_map.get(k))
        if ov != nv:
            diffs.append({"field": k, "label": perm_display_name(k), "before": ov, "after": nv})
    return diffs[:44]


def _clean_granted(raw: dict[str, bool | None]) -> dict[str, bool]:
    return {k: True for k, v in raw.items() if k in ALL_PERMS and v is True}


@router.get("/users")
def list_users(admin: dict = Depends(require_perm("can_manage_users"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, username, display_name, email, role, status, permissions_json, allowed_countries_json,
                          require_2fa, totp_verified, source, gz_user_id, gz_dept, last_login_at, created_at
                   FROM users ORDER BY id ASC"""
            )
            rows = cur.fetchall()
    for r in rows:
        eff = effective_perms(r)
        r["effective_perms"] = eff
        r["allowed_countries"] = [] if r["role"] == "super_admin" else normalize_country_list(r.get("allowed_countries_json"))
        r["perm_count"] = sum(1 for v in eff.values() if v)
        r["perm_total"] = len(ALL_PERMS)
        r["must_use_2fa"] = must_use_2fa(r)
    return rows


@router.post("/users")
def create_user(req: UserCreateReq, request: Request, admin: dict = Depends(require_perm("can_manage_users"))):
    uname = req.username.strip()
    if not USER_RE.fullmatch(uname):
        raise HTTPException(status_code=400, detail="账号名需 3–32 位字母、数字、点或下划线")
    if req.role not in ROLE_PERMS or req.role == "super_admin":
        raise HTTPException(status_code=400, detail="新建账号仅支持普通账号，随后逐项授权")
    if len(req.password) < 8:
        raise HTTPException(status_code=400, detail="初始密码至少 8 位")
    perms = _clean_granted(req.permissions)
    ctry = normalize_country_list(req.allowed_countries)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE lower(username) = lower(%s)", (uname,))
            if cur.fetchone():
                raise HTTPException(status_code=409, detail="账号已存在")
            cur.execute(
                """INSERT INTO users (username, display_name, email, password_hash, role, status, require_2fa, permissions_json, allowed_countries_json, perms_initialized, source)
                   VALUES (%s,%s,%s,%s,%s,'active',%s,%s::jsonb,%s::jsonb,TRUE,'local') RETURNING id""",
                (uname, req.display_name.strip() or uname, req.email.strip().lower(), hash_password(req.password), req.role, req.require_2fa, json.dumps(perms), json.dumps(ctry)),
            )
            uid = int(cur.fetchone()["id"])
        conn.commit()
    request.state.audit_logged = True
    log_audit(
        admin["sub"], "user_create", uname, req_ip(request), True, f"新建普通账号 · 已授权 {len(perms)} 项 · 国家：{country_full_label(ctry)}",
        user_id=admin["uid"], actor_name=admin.get("display_name"), category="create", module="system",
        method="POST", path=request.url.path, resource_type="user", resource_id=str(uid),
        after_json={"username": uname, "display_name": req.display_name.strip() or uname, "email": req.email.strip().lower(), "require_2fa": req.require_2fa, "permissions": perms, "allowed_countries": ctry},
        user_agent=request.headers.get("user-agent", ""),
    )
    return {"ok": True, "id": uid}


@router.put("/users/permissions-matrix")
def save_permissions_matrix(req: MatrixSaveReq, request: Request, admin: dict = Depends(require_perm("can_manage_users"))):
    """Batch save direct per-account permissions and country scopes for non-super_admin accounts."""
    updated_cnt = 0
    ua = request.headers.get("user-agent", "")
    ip = req_ip(request)
    all_uids = dict.fromkeys(list(req.users.keys()) + list(req.countries.keys()))
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for uid_str in all_uids:
                if not str(uid_str).isdigit():
                    continue
                uid = int(uid_str)
                cur.execute("SELECT id, username, display_name, role, status, permissions_json, allowed_countries_json, require_2fa, totp_verified FROM users WHERE id = %s", (uid,))
                target = cur.fetchone()
                if not target or target["role"] == "super_admin":
                    continue
                old_eff = effective_perms(target)
                raw_map = req.users.get(uid_str)
                cleaned = _clean_granted(raw_map) if isinstance(raw_map, dict) else _clean_granted(target["permissions_json"] or {})
                new_eff = {k: bool(cleaned.get(k)) for k in ALL_PERMS}
                if uid == admin["uid"] and not new_eff.get("can_manage_users"):
                    raise HTTPException(status_code=400, detail="不能取消自己的账号与权限管理权限")
                diffs = _perm_diffs(old_eff, new_eff) if isinstance(raw_map, dict) else []
                old_ctry = normalize_country_list(target.get("allowed_countries_json"))
                new_ctry = normalize_country_list(req.countries[uid_str]) if uid_str in req.countries else old_ctry
                c_diffs = [{"field": "allowed_countries", "label": "负责国家范围", "before": country_full_label(old_ctry), "after": country_full_label(new_ctry)}] if new_ctry != old_ctry else []
                if not diffs and not c_diffs:
                    continue
                newly_crit = isinstance(raw_map, dict) and (not target["totp_verified"]) and any(new_eff.get(k) and not old_eff.get(k) for k in PRIVILEGED_PERMS)
                bump = 1 if newly_crit else 0
                cur.execute(
                    "UPDATE users SET permissions_json = %s::jsonb, allowed_countries_json = %s::jsonb, perms_initialized = TRUE, token_version = token_version + %s WHERE id = %s",
                    (json.dumps(cleaned), json.dumps(new_ctry), bump, uid),
                )
                updated_cnt += 1
                all_d = c_diffs + diffs
                plus = sum(1 for d in diffs if d["after"])
                minus = sum(1 for d in diffs if not d["after"])
                tag = f"逐项授权 +{plus}/-{minus}：" if diffs else ""
                log_audit(
                    admin["sub"], "user_patch", target["username"], ip, True,
                    f"{tag}{format_diff_summary(all_d)}",
                    user_id=admin["uid"], actor_name=admin.get("display_name"), category="update", module="system",
                    method="PUT", path=request.url.path, resource_type="user", resource_id=str(uid),
                    before_json={k: v for k, v in old_eff.items() if v} | {"allowed_countries": old_ctry},
                    after_json=cleaned | {"allowed_countries": new_ctry}, diff_json=all_d, user_agent=ua,
                )
        conn.commit()
    request.state.audit_logged = True
    return {"ok": True, "updated": updated_cnt}


@router.patch("/users/{uid}")
def patch_user(uid: int, req: UserPatchReq, request: Request, admin: dict = Depends(require_perm("can_manage_users"))):
    if req.role is not None and req.role not in ROLE_PERMS:
        raise HTTPException(status_code=400, detail="无效角色")
    if req.status is not None and req.status not in ("active", "disabled", "pending_approval"):
        raise HTTPException(status_code=400, detail="无效状态")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE id = %s", (uid,))
            target = cur.fetchone()
            if not target:
                raise HTTPException(status_code=404, detail="账号不存在")
            if target["id"] == admin["uid"] and req.status and req.status != "active":
                raise HTTPException(status_code=400, detail="不能停用自己")
            if target["role"] == "super_admin" and ((req.role and req.role != "super_admin") or (req.status and req.status != "active") or req.permissions is not None or req.allowed_countries is not None):
                raise HTTPException(status_code=400, detail="超级管理员固定拥有全部权限和国家范围且不可停用或降级")
            old_eff = effective_perms(target)
            old_ctry = normalize_country_list(target.get("allowed_countries_json"))
            new_ctry = normalize_country_list(req.allowed_countries) if req.allowed_countries is not None else old_ctry
            c_diffs = [{"field": "allowed_countries", "label": "负责国家范围", "before": country_full_label(old_ctry), "after": country_full_label(new_ctry)}] if new_ctry != old_ctry else []
            if req.permissions is not None:
                perms = _clean_granted(req.permissions)
                new_eff = {k: bool(perms.get(k)) for k in ALL_PERMS}
                if target["id"] == admin["uid"] and not new_eff.get("can_manage_users"):
                    raise HTTPException(status_code=400, detail="不能取消自己的账号与权限管理权限")
                p_diffs = _perm_diffs(old_eff, new_eff)
                newly_crit = (not target["totp_verified"]) and any(new_eff.get(k) and not old_eff.get(k) for k in PRIVILEGED_PERMS)
            else:
                perms = _clean_granted(target["permissions_json"] or {}) if target["role"] != "super_admin" else {}
                p_diffs = []
                newly_crit = False
            bump = 1 if (req.force_logout or (req.status and req.status != "active") or (req.require_2fa is True and not target["totp_verified"]) or newly_crit) else 0
            cur.execute(
                """UPDATE users SET
                       display_name = COALESCE(%s, display_name),
                       email = COALESCE(%s, email),
                       role = COALESCE(%s, role),
                       status = COALESCE(%s, status),
                       require_2fa = COALESCE(%s, require_2fa),
                       permissions_json = %s::jsonb,
                       allowed_countries_json = %s::jsonb,
                       perms_initialized = TRUE,
                       token_version = token_version + %s
                   WHERE id = %s RETURNING id, username, role, status, require_2fa, permissions_json, allowed_countries_json""",
                (req.display_name, req.email, req.role, req.status, req.require_2fa, json.dumps(perms), json.dumps(new_ctry), bump, uid),
            )
            updated = cur.fetchone()
        conn.commit()
    base_diffs = compute_diff(
        {k: target.get(k) for k in ("display_name", "email", "status", "require_2fa")},
        {"display_name": req.display_name if req.display_name is not None else target.get("display_name"),
         "email": req.email if req.email is not None else target.get("email"),
         "status": updated["status"], "require_2fa": updated["require_2fa"]},
    )
    all_diffs = base_diffs + c_diffs + p_diffs
    detail = format_diff_summary(all_diffs) if all_diffs else ("强制下线" if req.force_logout else "无变更")
    request.state.audit_logged = True
    log_audit(
        admin["sub"], "user_patch", target["username"], req_ip(request), True, detail,
        user_id=admin["uid"], actor_name=admin.get("display_name"), category="update", module="system",
        method="PATCH", path=request.url.path, resource_type="user", resource_id=str(uid),
        before_json=({k: v for k, v in old_eff.items() if v} if req.permissions is not None else {k: target.get(k) for k in ("display_name", "email", "status", "require_2fa")}) | {"allowed_countries": old_ctry},
        after_json=(perms if req.permissions is not None else {"display_name": updated.get("display_name"), "status": updated["status"], "require_2fa": updated["require_2fa"]}) | {"allowed_countries": new_ctry},
        diff_json=all_diffs or None, user_agent=request.headers.get("user-agent", ""),
    )
    updated["allowed_countries"] = [] if updated["role"] == "super_admin" else new_ctry
    return updated


@router.post("/users/{uid}/reset-2fa")
def reset_user_2fa(uid: int, request: Request, admin: dict = Depends(require_perm("can_manage_users"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE users SET totp_secret_enc = '', totp_verified = FALSE, last_totp_step = 0,
                       totp_recovery_hashes = '[]'::jsonb, token_version = token_version + 1
                   WHERE id = %s RETURNING username""",
                (uid,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="账号不存在")
        conn.commit()
    request.state.audit_logged = True
    log_audit(
        admin["sub"], "user_reset_2fa", row["username"], req_ip(request), True, "管理员重置 2FA 并强制下线",
        user_id=admin["uid"], actor_name=admin.get("display_name"), category="update", module="system",
        method="POST", path=request.url.path, resource_type="user", resource_id=str(uid),
        user_agent=request.headers.get("user-agent", ""),
    )
    return {"ok": True}


@router.get("/auth/audit-logs")
def audit_logs(admin: dict = Depends(require_perm("can_manage_users"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM auth_audit_logs ORDER BY id DESC LIMIT 80")
            return cur.fetchall()


@router.post("/erp/users/sync")
def sync_erp_users(req: ErpUserSyncReq, _tok: str = Depends(require_sync_token)):
    """Reserved interface for pulling Guangzhou ERP accounts (new accounts start with 0 perms until granted)."""
    created = updated = 0
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for item in req.users:
                st = "active" if item.active else "disabled"
                cur.execute("SELECT id FROM users WHERE gz_user_id = %s OR username = %s LIMIT 1", (item.gz_user_id, item.username))
                row = cur.fetchone()
                if row:
                    cur.execute(
                        "UPDATE users SET display_name=%s, email=%s, status=%s, source='gz_erp', gz_user_id=%s, gz_dept=%s WHERE id=%s",
                        (item.display_name or item.username, item.email.lower(), st, item.gz_user_id, item.dept, row["id"]),
                    )
                    updated += 1
                else:
                    cur.execute(
                        """INSERT INTO users (username, display_name, email, password_hash, role, status, source, gz_user_id, gz_dept, permissions_json, perms_initialized)
                           VALUES (%s,%s,%s,%s,'member',%s,'gz_erp',%s,%s,'{}'::jsonb,TRUE)""",
                        (item.username, item.display_name or item.username, item.email.lower(), hash_password("GzSyncTemp!2026"), st, item.gz_user_id, item.dept),
                    )
                    created += 1
        conn.commit()
    log_audit("gz_erp_sync", "erp_users_sync", "gz_erp", "erp", True, f"created={created} updated={updated}", category="update", module="system")
    return {"created": created, "updated": updated}


@router.get("/erp/users/status")
def erp_user_sync_status(admin: dict = Depends(require_perm("can_manage_users"))):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt, MAX(created_at) AS last_at FROM users WHERE source = 'gz_erp'")
            r = cur.fetchone() or {}
    return {"gz_user_count": int(r.get("cnt") or 0), "last_sync_at": r.get("last_at"), "endpoint": "/api/v1/erp/users/sync"}
