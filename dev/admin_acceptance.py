#!/usr/bin/env python3
"""Acceptance checks for accounts, 2FA login and role limits against the LOCAL stack (dev/run_local.sh, fresh dev/reset_local_db.py).
  python3 dev/admin_acceptance.py
The built-in admin must pass Google Authenticator: dev/local_login.py binds it for the LOCAL admin and computes the codes."""
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from local_login import login  # noqa: E402

BASE = os.environ.get("BASE", "http://127.0.0.1:8100") + "/api/v1"
res: list[tuple[str, bool]] = []


def call(method, path, body=None, tok=None, headers=None):
    h = {"content-type": "application/json", **({"Authorization": "Bearer " + tok} if tok else {}), **(headers or {})}
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def ok(name, cond, detail=""):
    res.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (" — " + str(detail)[:150] if detail else ""))


def admin_login() -> str:
    """Password, then Google Authenticator for the local admin (binds it on first use; see dev/local_login.py)."""
    s, r = call("POST", "/auth/login", {"username": "admin", "password": os.environ.get("ADMIN_PASSWORD", "local-admin")})
    ok("管理员密码通过后要求 Google 验证，不直接发放令牌", s == 200 and r.get("mfa_required") and "token" not in r)
    tok = login(BASE, "admin", os.environ.get("ADMIN_PASSWORD", "local-admin"), wrong_code_check=lambda st: ok("错误的验证码被拒绝", st == 401))
    ok("验证码正确后登录成功", bool(tok))
    return tok


def main():
    print("1. 管理员两段式登录")
    admin = admin_login()
    u, pw = f"acc{int(time.time())}", "Test-pass-2026x"

    print("\n2. 注册 → 待审批 → 批准")
    ok("弱密码被拒绝", call("POST", "/auth/register", {"username": u, "password": "short1", "display_name": "验收"})[0] == 400)
    s, r = call("POST", "/auth/register", {"username": u, "password": pw, "display_name": "验收业务员"})
    ok("注册成功并进入待审批", s == 200 and r["status"] == "pending_approval")
    ok("同名不能重复注册", call("POST", "/auth/register", {"username": u.upper(), "password": pw})[0] == 409)
    ok("批准前不能登录", call("POST", "/auth/login", {"username": u, "password": pw})[0] == 403)
    users = call("GET", "/users", tok=admin)[1]
    uid = next(x["id"] for x in users if x["username"] == u)
    aid = next(x["id"] for x in users if x["username"] == "admin")
    ok("账号列表不含密码与 2FA 密钥", all("password_hash" not in x and "totp_secret_enc" not in x for x in users))
    ok("批准并分配角色", call("PATCH", f"/users/{uid}", {"status": "active", "role": "sales"}, admin)[0] == 200)
    s, r = call("POST", "/auth/login", {"username": u, "password": pw})
    sales = r.get("token")
    ok("批准后可以登录，角色是外贸业务", s == 200 and r.get("role") == "sales", r)

    print("\n3. 角色只限制操作，不限制查看")
    ok("业务能看报价、订单、客户、待办、资料", all(call("GET", p, tok=sales)[0] == 200 for p in ("/quotes", "/orders", "/leads", "/inbox", "/docs")))
    s, r = call("POST", "/quotes/999999/approve", {}, sales)
    ok("业务不能审批报价", s == 403, r.get("detail"))
    ok("业务不能退回报价", call("POST", "/quotes/999999/reject", {"reason": "x"}, sales)[0] == 403)
    ok("业务不能审批技术资料", call("POST", "/docs/999999/approve", None, sales)[0] == 403)
    ok("业务不能补录成本", call("POST", "/erp/materials/manual", {"sku": "ACC-HC-02", "name": "x", "unit_cost_usd": 1}, sales)[0] == 403)
    ok("业务不能确认入库", call("POST", "/leads/999999/confirm-crm", {}, sales)[0] == 403)
    ok("业务不能改或测试模型密钥", call("PUT", "/llm/providers/openai", {"default_model": "x"}, sales)[0] == 403 and call("POST", "/llm/providers/openai/test", None, sales)[0] == 403)
    ok("业务不能看账号列表和安全记录", call("GET", "/users", tok=sales)[0] == 403 and call("GET", "/auth/audit-logs", tok=sales)[0] == 403)
    ok("管理员能过审批的权限检查（400 = 报价不存在）", call("POST", "/quotes/999999/approve", {}, admin)[0] == 400)
    rl = call("GET", "/auth/roles", tok=sales)[1]
    ok("权限表可读，含 6 种角色", len(rl["roles"]) == 6 and any(p["key"] == "can_approve_quote" and "manager" in p["roles"] and "sales" not in p["roles"] for p in rl["perms"]))

    print("\n3b. 只读访客：能看不能改")
    viewer = login(BASE, "viewer2", "local-viewer2")
    ok("只读访客能看报价与客户", call("GET", "/quotes", tok=viewer)[0] == 200 and call("GET", "/leads", tok=viewer)[0] == 200)
    s, r = call("POST", "/quotes/parse", {"command": "给 X 做报价：20W 导轨射灯，500 套"}, viewer)
    ok("只读访客不能创建 / 解析报价", s == 403, r.get("detail"))
    ok("只读访客不能录入线索、上传资料、发起搜客或背调", all(call("POST", p, b, viewer)[0] == 403 for p, b in
       (("/leads", {"name": "x"}), ("/discovery/run", {}), ("/research/tasks", {}), ("/agent/tasks", {"goal": "x"}), ("/ppt/generate", {}))))
    ok("只读访客可以使用自己的 GPT 会话、保存自己的布局", call("POST", "/agent/conversations", {"title": "只读访客"}, viewer)[0] == 200
       and call("PUT", "/workflows/lead/layout", {"layout": {}}, viewer)[0] != 403)
    ok("只读访客可以改自己的密码（接口可达）", call("POST", "/auth/change-password", {"old_password": "wrong", "new_password": "x"}, viewer)[0] == 400)
    vid = next(x["id"] for x in users if x["username"] == "viewer2")
    call("PATCH", f"/users/{vid}", {"role": "sales"}, admin)
    ok("改成外贸业务后，同一个登录立刻可以写", call("POST", "/leads", {"name": "Viewer Upgrade Test Co"}, viewer)[0] == 200)
    call("PATCH", f"/users/{vid}", {"role": "viewer"}, admin)
    ok("改回只读访客后立刻不能写", call("POST", "/leads", {"name": "Viewer Downgrade Test Co"}, viewer)[0] == 403)

    print("\n4. 改角色、停用立即生效")
    ok("改为主管", call("PATCH", f"/users/{uid}", {"role": "manager"}, admin)[0] == 200)
    s, r = call("GET", "/quotes", tok=sales)
    ok("升为主管后，没做 Google 验证的旧登录立即失效", s == 401, r.get("detail"))
    call("PATCH", f"/users/{uid}", {"role": "sales"}, admin)
    ok("改回业务后原登录恢复可用", call("GET", "/quotes", tok=sales)[0] == 200)
    ok("停用", call("PATCH", f"/users/{uid}", {"status": "disabled"}, admin)[0] == 200)
    ok("停用后旧令牌立即失效、也不能登录", call("GET", "/quotes", tok=sales)[0] == 401 and call("POST", "/auth/login", {"username": u, "password": pw})[0] == 403)
    ok("重新启用", call("PATCH", f"/users/{uid}", {"status": "active"}, admin)[0] == 200)

    print("\n5. 密码：管理员重置、本人修改")
    s, r = call("POST", f"/users/{uid}/reset-password", None, admin)
    temp = r.get("temp_password", "")
    ok("重置后旧密码失效", s == 200 and call("POST", "/auth/login", {"username": u, "password": pw})[0] == 401)
    t2 = call("POST", "/auth/login", {"username": u, "password": temp})[1].get("token")
    ok("临时密码可登录", bool(t2))
    ok("当前密码不对不能改", call("POST", "/auth/change-password", {"old_password": "wrong", "new_password": "New-pass-2027x"}, t2)[0] == 400)
    ok("新密码太弱不能改", call("POST", "/auth/change-password", {"old_password": temp, "new_password": "short"}, t2)[0] == 400)
    s, r = call("POST", "/auth/change-password", {"old_password": temp, "new_password": "New-pass-2027x"}, t2)
    ok("本人修改密码", s == 200 and r.get("token"))
    ok("改密后旧令牌失效、新令牌可用", call("GET", "/auth/me", tok=t2)[0] == 401 and call("GET", "/auth/me", tok=r["token"])[0] == 200)

    print("\n6. 保护措施")
    ok("不能停用自己", call("PATCH", f"/users/{aid}", {"status": "disabled"}, admin)[0] == 400)
    ok("不能改自己的角色", call("PATCH", f"/users/{aid}", {"role": "sales"}, admin)[0] == 400)
    ok("内置超管密码不能在界面修改或被重置", call("POST", "/auth/change-password", {"old_password": "local-admin", "new_password": "Whatever-12345"}, admin)[0] == 400
       and call("POST", f"/users/{aid}/reset-password", None, admin)[0] == 400)
    acts = {a["action"] for a in call("GET", "/auth/audit-logs", tok=admin)[1]}
    ok("安全记录包含注册、改账号、重置与修改密码", {"register", "user_patch", "user_reset_password", "password_change"} <= acts, sorted(acts))
    ok("未登录不能访问", call("GET", "/users")[0] == 401 and call("GET", "/quotes")[0] == 401)
    call("PATCH", f"/users/{uid}", {"status": "disabled"}, admin)
    n = sum(p for _, p in res)
    print(f"\n合计 {len(res)} 项，通过 {n}，失败 {len(res) - n}")
    raise SystemExit(0 if n == len(res) else 1)


if __name__ == "__main__":
    main()
