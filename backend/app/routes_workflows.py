"""Per-account saved Agent layouts, 23 preset Agent catalog, 6 preset workflow templates, and custom workflows."""
import datetime
import json
import re
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .auth import require_perm, require_user
from .db import pool

router = APIRouter(prefix="/api/v1/workflows", tags=["workflows"])

AGENT_CATALOG = [
    {"id": "src", "name": "客户搜寻", "group": "获客与背调", "base": "lead", "desc": "多渠道搜索东南亚商业照明客户"},
    {"id": "enr", "name": "深度背调", "group": "获客与背调", "base": "lead", "desc": "抓取官网产品/案例/联系方式 + A4 PDF"},
    {"id": "crm", "name": "审阅入库", "group": "获客与背调", "base": "lead", "desc": "去重校验后写入广州正式 CRM（归属当前审核账号）"},
    {"id": "out", "name": "营销触达", "group": "获客与背调", "base": "lead", "desc": "匹配官网 78 款灯具生成图文开发信"},
    {"id": "rep", "name": "回复解析", "group": "沟通与匹配", "base": "lead", "desc": "解析客户询盘与需求并起草追问/回复"},
    {"id": "gpt", "name": "GPT 通用 Agent", "group": "通用智能", "base": "lead", "desc": "去背/官网核对/英文方案/文档处理中心"},
    {"id": "ppt", "name": "PPT 方案 Agent", "group": "通用智能", "base": "lead", "desc": "文字/Word/PDF/Excel/图片/客户背调一键生成可编辑 .pptx"},
    {"id": "match", "name": "产品匹配", "group": "沟通与匹配", "base": "lead", "desc": "按功率/芯片/安装方式推荐 Artdon 产品"},
    {"id": "cmd", "name": "一句话指令解析", "group": "报价与订单", "base": "quote", "desc": "自然语言拆解报价需求"},
    {"id": "cfg", "name": "配置校验", "group": "报价与订单", "base": "lead", "desc": "校验功率/芯片/电源/配件规则组合"},
    {"id": "cost", "name": "成本查询", "group": "报价与订单", "base": "lead", "desc": "查询易飞 ERP 物料成本与数量阶梯"},
    {"id": "quo", "name": "报价草稿", "group": "报价与订单", "base": "lead", "desc": "计算单价/总价并生成阶梯报价草稿"},
    {"id": "appr", "name": "报价审批", "group": "报价与订单", "base": "lead", "desc": "正式对外报价负责人审批闸门"},
    {"id": "conf", "name": "客户确认", "group": "报价与订单", "base": "lead", "desc": "发出报价并追踪客户确认状态"},
    {"id": "ord", "name": "ERP 订单", "group": "报价与订单", "base": "lead", "desc": "客户确认后创建易飞 ERP 销售订单"},
    {"id": "up", "name": "模型上传", "group": "技术资料", "base": "doc", "desc": "登记 STEP/CAD 灯具三维模型"},
    {"id": "mdl", "name": "模型处理", "group": "技术资料", "base": "doc", "desc": "拆解渲染用几何与 CAD 三视图数据"},
    {"id": "mat", "name": "材质与灯光", "group": "技术资料", "base": "doc", "desc": "套用哑黑/柔光棚光学材质预设"},
    {"id": "rnd", "name": "3D 渲染", "group": "技术资料", "base": "doc", "desc": "生成高质感灯具产品渲染图"},
    {"id": "cad", "name": "CAD 投影", "group": "技术资料", "base": "doc", "desc": "生成正/侧/俯视工程三视图"},
    {"id": "dim", "name": "尺寸标注", "group": "技术资料", "base": "doc", "desc": "标注 CAD 精确外形与开孔尺寸"},
    {"id": "ds", "name": "Data Sheet 合成", "group": "技术资料", "base": "doc", "desc": "自动排版灯具规格书 PDF"},
    {"id": "dappr", "name": "资料审批", "group": "技术资料", "base": "doc", "desc": "技术规格书上线前人工复核"},
    {"id": "lib", "name": "产品资料库", "group": "技术资料", "base": "doc", "desc": "归档同步至官网与销售库"},
]
VALID_AGENT_IDS = {a["id"] for a in AGENT_CATALOG}

WORKFLOW_TEMPLATES = [
    {"key": "lead", "title": "① 获客到订单（完整标准流）", "builtin": True, "agents": ["src", "enr", "crm", "out", "rep", "match", "cfg", "cost", "quo", "appr", "conf", "ord", "gpt", "ppt"], "desc": "从海外拓客、背调、广州 CRM 入库到报价订单全链路"},
    {"key": "quote", "title": "② 一句话快速报价", "builtin": True, "agents": ["cmd", "cfg", "cost", "quo", "appr", "conf", "ord"], "desc": "自然语言直达配置校验、成本核算与报价单"},
    {"key": "doc", "title": "③ 灯具技术资料生成", "builtin": True, "agents": ["up", "mdl", "mat", "rnd", "cad", "dim", "ds", "dappr", "lib"], "desc": "3D 模型 → 渲染 + CAD → Data Sheet 自动生成"},
    {"key": "tpl_fast_sea", "title": "④ 极速东南亚拓客流", "builtin": False, "agents": ["src", "enr", "crm", "out", "gpt"], "agents_edges": [["src", "enr"], ["enr", "crm"], ["crm", "out"], ["out", "gpt"]], "desc": "专为外贸拓客定制：搜客 → 背调 PDF → 入库广州 CRM → 开发信 → GPT"},
    {"key": "tpl_key_acct", "title": "⑤ 大客户项目攻坚流", "builtin": False, "agents": ["enr", "crm", "gpt", "match", "quo", "appr"], "agents_edges": [["enr", "crm"], ["crm", "gpt"], ["gpt", "match"], ["match", "quo"], ["quo", "appr"]], "desc": "聚焦已获取大客户：深度背调 → 方案加工 → 选型报价 → 审批"},
    {"key": "tpl_inquiry", "title": "⑥ 询盘快响与选型报价流", "builtin": False, "agents": ["rep", "gpt", "match", "cfg", "cost", "quo"], "agents_edges": [["rep", "gpt"], ["gpt", "match"], ["match", "cfg"], ["cfg", "cost"], ["cost", "quo"]], "desc": "收到客户回复/询盘后快速匹配灯具配置并核算报价"},
    {"key": "tpl_ppt_pitch", "title": "⑦ 客户方案 PPT 速成流", "builtin": False, "agents": ["enr", "match", "quo", "ppt"], "agents_edges": [["enr", "match"], ["match", "quo"], ["quo", "ppt"]], "desc": "客户背调 → 产品匹配 → 阶梯报价 → 一键生成定制照明方案 PPT"},
]


class LayoutReq(BaseModel):
    layout: dict[str, dict[str, float | int]]


class WorkflowCreateReq(BaseModel):
    wf_key: str = ""
    title: str
    template_key: str = ""
    agent_ids: list[str]
    edges: list[list[str]] | None = None
    layout: dict[str, dict[str, float | int]] = {}


def _clean_edges(agent_ids: list[str], raw: list[list[str]]) -> list[list[str]]:
    """去掉无效、自连、重复的连线；连线形成循环时拒绝（循环会让下游永远等不到上游完成）。"""
    out: list[list[str]] = []
    for e in raw:
        if len(e) == 2 and e[0] in agent_ids and e[1] in agent_ids and e[0] != e[1] and [e[0], e[1]] not in out:
            out.append([e[0], e[1]])
    nxt: dict[str, list[str]] = {a: [] for a in agent_ids}
    indeg = {a: 0 for a in agent_ids}
    for a, b in out:
        nxt[a].append(b)
        indeg[b] += 1
    queue = [a for a in agent_ids if indeg[a] == 0]
    seen = 0
    while queue:
        a = queue.pop()
        seen += 1
        for b in nxt[a]:
            indeg[b] -= 1
            if indeg[b] == 0:
                queue.append(b)
    if seen != len(agent_ids):
        raise HTTPException(status_code=400, detail="连线形成了循环，请删除其中一条再保存")
    return out


def _auto_grid(agent_ids: list[str], existing_edges: list[list[str]] | None) -> tuple[dict[str, dict[str, float]], list[list[str]]]:
    """edges 为 None（旧版只勾选 AGENT）时按顺序自动串联；显式传入（包括空列表）则完全按用户连线保存。"""
    lay: dict[str, dict[str, float]] = {}
    for idx, aid in enumerate(agent_ids):
        col, row = idx % 5, idx // 5
        lay[aid] = {"x": col * 320, "y": 40 + row * 220, "s": 1}
    if existing_edges is None:
        return lay, [[agent_ids[i], agent_ids[i + 1]] for i in range(len(agent_ids) - 1)]
    return lay, _clean_edges(agent_ids, existing_edges)


def _clean_layout(aids: list[str], lay: dict[str, dict[str, float | int]]) -> dict[str, dict[str, float]]:
    return {k: {"x": round(float(v.get("x", 0))), "y": round(float(v.get("y", 0))), "s": max(0.75, min(1.85, float(v.get("s", 1))))}
            for k, v in lay.items() if k in aids}


@router.get("/catalog")
def get_catalog(user: dict = Depends(require_user)):
    return {"agents": AGENT_CATALOG, "templates": WORKFLOW_TEMPLATES}


@router.get("")
def list_user_workflows(user: dict = Depends(require_user)):
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT wf_key, title, base_scene, is_builtin, agent_ids_json, edges_json, layout_json, views_json, updated_at FROM user_workflows WHERE user_id = %s ORDER BY id ASC", (user["uid"],))
            return cur.fetchall()


@router.post("")
def create_workflow(req: WorkflowCreateReq, user: dict = Depends(require_perm("can_edit_workflows"))):
    aids = [a for a in dict.fromkeys(req.agent_ids) if a in VALID_AGENT_IDS]
    if not aids:
        raise HTTPException(status_code=400, detail="请至少选择 1 个预设 AGENT")
    title = req.title.strip()[:40]
    if not title:
        raise HTTPException(status_code=400, detail="工作流名称不能为空")
    raw_key = re.sub(r"[^a-zA-Z0-9_]+", "_", req.wf_key.strip()).strip("_") or ""
    tpl_edges = next((t.get("agents_edges", []) for t in WORKFLOW_TEMPLATES if t["key"] == req.template_key), [])
    auto_lay, edges = _auto_grid(aids, req.edges if req.edges is not None else (tpl_edges or None))
    lay = _clean_layout(aids, req.layout or auto_lay)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if not raw_key or raw_key in ("lead", "quote", "doc"):
                cur.execute("SELECT COALESCE(MAX(id),0)+1 AS nxt FROM user_workflows")
                raw_key = f"wf_{cur.fetchone()['nxt']}"
            cur.execute(
                """INSERT INTO user_workflows (user_id, wf_key, title, base_scene, is_builtin, agent_ids_json, edges_json, layout_json)
                   VALUES (%s,%s,%s,'custom',FALSE,%s::jsonb,%s::jsonb,%s::jsonb)
                   ON CONFLICT (user_id, wf_key) DO UPDATE SET
                       title=EXCLUDED.title, agent_ids_json=EXCLUDED.agent_ids_json, edges_json=EXCLUDED.edges_json,
                       layout_json=EXCLUDED.layout_json, updated_at=NOW()
                   RETURNING wf_key, title, base_scene, is_builtin, agent_ids_json, edges_json, layout_json""",
                (user["uid"], raw_key, title, json.dumps(aids), json.dumps(edges), json.dumps(lay)),
            )
            row = cur.fetchone()
        conn.commit()
    return row


@router.put("/{wf_key}")
def update_workflow(wf_key: str, req: WorkflowCreateReq, user: dict = Depends(require_perm("can_edit_workflows"))):
    if wf_key in ("lead", "quote", "doc"):
        raise HTTPException(status_code=400, detail="内置主工作流请使用布局保存接口")
    aids = [a for a in dict.fromkeys(req.agent_ids) if a in VALID_AGENT_IDS]
    if not aids:
        raise HTTPException(status_code=400, detail="请至少选择 1 个预设 AGENT")
    title = req.title.strip()[:40]
    if not title:
        raise HTTPException(status_code=400, detail="工作流名称不能为空")
    auto_lay, edges = _auto_grid(aids, req.edges)
    lay = _clean_layout(aids, req.layout or auto_lay)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE user_workflows SET title=%s, agent_ids_json=%s::jsonb, edges_json=%s::jsonb, layout_json=%s::jsonb, updated_at=NOW()
                   WHERE user_id=%s AND wf_key=%s
                   RETURNING wf_key, title, base_scene, is_builtin, agent_ids_json, edges_json, layout_json""",
                (title, json.dumps(aids), json.dumps(edges), json.dumps(lay), user["uid"], wf_key),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="工作流不存在")
        conn.commit()
    return row


@router.put("/{wf_key}/layout")
def save_layout(wf_key: str, req: LayoutReq, user: dict = Depends(require_user)):
    cleaned = {k: {"x": round(float(v.get("x", 0))), "y": round(float(v.get("y", 0))), "s": max(0.75, min(1.85, float(v.get("s", 1))))}
               for k, v in req.layout.items()}
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO user_workflows (user_id, wf_key, title, base_scene, is_builtin, layout_json)
                   VALUES (%s,%s,%s,%s,%s,%s::jsonb)
                   ON CONFLICT (user_id, wf_key) DO UPDATE SET layout_json = EXCLUDED.layout_json, updated_at = NOW()""",
                (user["uid"], wf_key, wf_key, wf_key if wf_key in ("lead", "quote", "doc") else "custom", wf_key in ("lead", "quote", "doc"), json.dumps(cleaned)),
            )
        conn.commit()
    return {"ok": True, "wf_key": wf_key}


class ViewReq(BaseModel):
    name: str = "mine"
    layout: dict[str, dict[str, float | int]] | None = None


@router.put("/{wf_key}/views")
def save_view(wf_key: str, req: ViewReq, user: dict = Depends(require_user)):
    """保存 / 删除账号自己的命名布局（例如「我的布局」）；layout 为 null 表示删除。只影响自己的视图，不改工作流结构。"""
    name = req.name.strip()
    if not re.fullmatch(r"[a-z0-9_]{1,20}", name):
        raise HTTPException(status_code=400, detail="布局名称无效")
    builtin = wf_key in ("lead", "quote", "doc")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            if req.layout is None:
                cur.execute("UPDATE user_workflows SET views_json = views_json - %s, updated_at = NOW() WHERE user_id=%s AND wf_key=%s RETURNING views_json",
                            (name, user["uid"], wf_key))
            elif not builtin:
                val = {"layout": _clean_layout(list(req.layout.keys()), req.layout), "saved_at": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat() + "Z"}
                cur.execute("UPDATE user_workflows SET views_json = views_json || %s::jsonb, updated_at = NOW() WHERE user_id=%s AND wf_key=%s RETURNING views_json",
                            (json.dumps({name: val}), user["uid"], wf_key))
            else:
                val = {"layout": _clean_layout(list(req.layout.keys()), req.layout), "saved_at": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat() + "Z"}
                cur.execute(
                    """INSERT INTO user_workflows (user_id, wf_key, title, base_scene, is_builtin, views_json)
                       VALUES (%s,%s,%s,%s,%s,%s::jsonb)
                       ON CONFLICT (user_id, wf_key) DO UPDATE SET views_json = user_workflows.views_json || EXCLUDED.views_json, updated_at = NOW()
                       RETURNING views_json""",
                    (user["uid"], wf_key, wf_key, wf_key if builtin else "custom", builtin, json.dumps({name: val})),
                )
            row = cur.fetchone()
            if row is None and not builtin:
                raise HTTPException(status_code=404, detail="工作流不存在")
        conn.commit()
    return {"ok": True, "wf_key": wf_key, "views": (row or {}).get("views_json") or {}}


@router.delete("/{wf_key}")
def delete_workflow(wf_key: str, user: dict = Depends(require_perm("can_edit_workflows"))):
    if wf_key in ("lead", "quote", "doc"):
        raise HTTPException(status_code=400, detail="内置主工作流不可删除")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM user_workflows WHERE user_id=%s AND wf_key=%s RETURNING id", (user["uid"], wf_key))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="工作流不存在")
        conn.commit()
    return {"ok": True}
