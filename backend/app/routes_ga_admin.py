"""GPT general agent admin/capability, preference & dev-sample endpoints."""
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from . import ga_files as F
from .auth import require_perm, require_user
from .ga_llm import CAPS, CapError, config, mode_of, probe, q, samples_on

router = APIRouter(tags=["gpt-agent"])
_me = lambda u: str(u.get("sub"))


def _need_admin(u: dict) -> None:
    if u.get("role") not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="只有管理员可以修改能力配置")


@router.get("/capabilities")
def capabilities(user: dict = Depends(require_user)):
    out = []
    for cap, (label, api) in CAPS.items():
        c = config(cap)
        try:
            mode = mode_of(cap)
        except CapError as exc:
            mode = "not_configured:" + str(exc)
        if cap == "voice" or (cap == "ocr" and not __import__("shutil").which("tesseract")):
            mode = "unsupported" if cap == "voice" else "unavailable"  # 语音本期不做；OCR 引擎未安装时如实显示
        out.append({"cap": cap, "label": label, "api": api, "provider": c.get("provider_name"), "model": c.get("model") or "", "enabled": c.get("enabled", True),
                    "is_fallback": c.get("is_fallback", False), "mode": mode, "probe_status": c.get("probe_status", "untested"), "probe_detail": c.get("probe_detail", ""),
                    "probed_at": c.get("probed_at"), "has_key": bool(c.get("api_key"))})
    return {"caps": out, "samples": samples_on(), "admin": user.get("role") == "admin"}


@router.put("/capabilities/{cap}")
def set_cap(cap: str, body: dict[str, Any], user: dict = Depends(require_perm("can_manage_llm"))):
    _need_admin(user)
    if cap not in CAPS:
        raise HTTPException(status_code=404, detail="未知能力")
    q("""INSERT INTO agent_capabilities (cap, provider, model, api_mode, enabled, is_fallback) VALUES (%s,%s,%s,%s,%s,%s)
         ON CONFLICT (cap) DO UPDATE SET provider=EXCLUDED.provider, model=EXCLUDED.model, api_mode=EXCLUDED.api_mode, enabled=EXCLUDED.enabled,
         is_fallback=EXCLUDED.is_fallback, probe_status='untested', updated_at=NOW()""",
      (cap, body.get("provider", "openai"), body.get("model", "").strip(), CAPS[cap][1], bool(body.get("enabled", True)), bool(body.get("is_fallback", False))))
    return {"ok": True}


@router.post("/capabilities/{cap}/probe")
async def run_probe(cap: str, user: dict = Depends(require_perm("can_manage_llm"))):
    _need_admin(user)
    status, detail = await probe(cap, _me(user))
    q("""INSERT INTO agent_capabilities (cap, probe_status, probe_detail, probed_at) VALUES (%s,%s,%s,NOW())
         ON CONFLICT (cap) DO UPDATE SET probe_status=EXCLUDED.probe_status, probe_detail=EXCLUDED.probe_detail, probed_at=NOW()""", (cap, status, detail[:300]))
    return {"cap": cap, "status": status, "detail": detail}


@router.get("/prefs")
def get_prefs(user: dict = Depends(require_user)):
    return q("SELECT * FROM agent_prefs WHERE owner=%s", (_me(user),), one=True) or {"enabled": False, "tone": "", "language": ""}


@router.put("/prefs")
def put_prefs(body: dict[str, Any], user: dict = Depends(require_user)):
    q("""INSERT INTO agent_prefs (owner, enabled, tone, language) VALUES (%s,%s,%s,%s) ON CONFLICT (owner) DO UPDATE SET enabled=EXCLUDED.enabled,
         tone=EXCLUDED.tone, language=EXCLUDED.language, updated_at=NOW()""", (_me(user), bool(body.get("enabled")), body.get("tone", "")[:60], body.get("language", "")[:30]))
    return {"ok": True}


@router.delete("/prefs")
def clear_prefs(user: dict = Depends(require_user)):
    q("DELETE FROM agent_prefs WHERE owner=%s", (_me(user),))
    return {"ok": True}


@router.post("/dev/samples")
def dev_samples(user: dict = Depends(require_perm("can_manage_llm"))):
    """Local only: put the test lamp photo, spec sheet, proposal and quote workbook into the user's files."""
    if not samples_on():
        raise HTTPException(status_code=404, detail="仅本地开发环境可用")
    from .ga_samples import lamp_photo, proposal_docx, quote_xlsx, spec_pdf
    rows = [F.save(_me(user), n, d(), "upload") for n, d in (("lumeo-tl20-photo.jpg", lamp_photo), ("lumeo-tl20-spec.pdf", spec_pdf),
                                                             ("hotel-lobby-proposal.docx", proposal_docx), ("quote-two-sheets.xlsx", quote_xlsx))]
    return [F.public(r) for r in rows]


@router.post("/dev/state")
def dev_state(body: dict[str, Any], user: dict = Depends(require_perm("can_manage_llm"))):
    if not samples_on():
        raise HTTPException(status_code=404, detail="仅本地开发环境可用")
    from .ga_samples import STATE
    for k in ("search_timeout", "site_down"):
        if k in body:
            STATE[k] = bool(body[k])
    return STATE
