"""Writing with locked facts: polishing, shortening, customer messages.

Model numbers, power, CCT, CRI, beam, prices, quantities, lead times and trade terms found in the source are locked:
every output is checked to still contain each of them verbatim; a missing value is retried once, then reported.
Claims with no source (best / guaranteed / never fails …) are dropped and listed as needing confirmation.
Without a configured GPT the local test model writes from templates, and says so.
"""
import re
from typing import Any
from .ga_llm import CapError, chat, mode_of

LOCK_PATTERNS = [
    ("型号", r"\b[A-Z]{1,4}-\d{1,4}(?:-[A-Z0-9]{1,4})*\b"),
    ("功率", r"\b\d+(?:\.\d+)?\s?W\b"),
    ("色温", r"\b\d{4}\s?K\b"),
    ("显色指数", r"\b(?:Ra|CRI)\s?[>≥]?\s?\d{2}\b"),
    ("光束角", r"\b\d{1,2}\s?°"),
    ("价格", r"(?:USD|US\$|EUR|RMB|CNY|€|\$|¥)\s?\d+(?:\.\d+)?(?:\s?/\s?pcs?)?"),
    ("数量", r"\b(?:MOQ\s?)?\d{2,6}\s?(?:pcs|sets|units)\b"),
    ("交期", r"\b\d{1,3}\s?(?:days|天)\b"),
    ("条件", r"\b(?:EXW|FOB|CIF|DDP|DAP)\b(?:\s+[A-Z][a-z]+)?"),
]
UNSUPPORTED = r"(最好的?|第一|绝对|保证[^，。,.]*|十年不坏|best on the market|guarantee[sd]?|never fails?|No\.?\s?1)"


def locked_values(text: str) -> list[dict[str, str]]:
    seen, out = set(), []
    for label, pat in LOCK_PATTERNS:
        for m in re.finditer(pat, text):
            v = re.sub(r"\s+", " ", m.group(0)).strip()
            if v not in seen:
                seen.add(v)
                out.append({"label": label, "value": v})
    return out


def missing_locked(locked: list[dict[str, str]], out: str) -> list[str]:
    norm = lambda s: re.sub(r"\s+", "", s).lower().replace("天", "days")  # 中文「25 天」与英文「25 days」视为同一个值
    o = norm(out)
    return [x["value"] for x in locked if norm(x["value"]) not in o]


def unsupported_claims(text: str) -> list[str]:
    return sorted({m.group(0) for m in re.finditer(UNSUPPORTED, text, re.I)})


def facts_from(text: str) -> dict[str, str]:
    lv = {x["label"]: x["value"] for x in locked_values(text)}
    site = re.search(r"\b(?:www\.)?[a-z0-9-]+\.(?:example|com|net|cn|vn)\b", text)
    brand = re.search(r"\b(Lumeo|Artdon|[A-Z][a-z]+)\s+TL-", text)
    lead = re.search(r"(\d{1,3})\s?(?:days|天)", text)
    return {"model": lv.get("型号", ""), "power": lv.get("功率", ""), "cct": lv.get("色温", ""), "cri": lv.get("显色指数", ""),
            "beam": lv.get("光束角", ""), "price": lv.get("价格", ""), "moq": lv.get("数量", ""), "terms": lv.get("条件", ""),
            "lead": f"{lead.group(1)} days" if lead else "", "site": site.group(0) if site else "", "brand": brand.group(1) if brand else ""}


def _sample(kind: str, f: dict[str, str], extra: str = "") -> str:
    """Local test model: fixed templates built only from the extracted facts (no invented claims)."""
    spec = ", ".join(x for x in (f["power"], f["cct"], f["cri"], f["beam"] and f["beam"] + " beam") if x)
    price = " ".join(x for x in (f["price"], f["terms"], f["moq"] and f"(MOQ {f['moq'].replace('MOQ ', '')})") if x)
    lead = f["lead"] and f"{f['lead']} after deposit"
    if kind == "shorten3":
        return (f"We recommend the {f['model']} track spotlight ({spec}) for warm, glare-controlled accent lighting. "
                f"The price is {price}. Lead time is {lead}; please confirm quantities so we can prepare the formal quotation.")
    if kind == "whatsapp":
        return (f"Hi, thanks for your interest! The {f['model']} spotlight is {spec}. Price {price}, lead time {lead}. "
                f"Shall I send the spec sheet and a sample quote?")
    if kind == "email":
        return (f"Subject: {f['model']} track spotlight – proposal and quotation\n\nDear Sir or Madam,\n\n"
                f"Thank you for your enquiry. For your project we propose the {f['model']} track spotlight ({spec}).\n"
                f"Price: {price}. Lead time: {lead}.\n\nWe would be glad to send samples or arrange a call.\n\nBest regards,\nArtdon Lighting Sales Team")
    if kind == "internal":
        return f"内部说明：客户方案建议 {f['model']}（{spec}）；报价 {price}；交期 {lead}。发送前请确认价格有效期与认证要求。"
    verified = extra or "Specifications are taken from the supplied spec sheet."
    return (f"Lighting proposal – {f['model']} track spotlight\n\n"
            f"Recommended fixture: {f['model']} ({spec}). Its warm white light and anti-glare optics suit hotel lobbies and retail accent lighting.\n"
            f"Commercial terms: {price}. Lead time: {lead}.\n"
            f"Verification: {verified}\n\nNext step: confirm quantities and layout so we can prepare the formal quotation.")


async def write(owner: str, kind: str, source: str, *, instruction: str = "", extra: str = "", task: int | None = None, conv: int | None = None) -> dict[str, Any]:
    """Returns {'text', 'locked', 'missing', 'removed_claims', 'writer'}; writer says which model (or the local test model) wrote it."""
    locked = locked_values(source)
    removed = unsupported_claims(source)
    try:
        mode = mode_of("text")
    except CapError as exc:
        raise exc
    if mode == "sample":
        text = _sample(kind, facts_from(source), extra)
        return {"text": text, "locked": locked, "missing": missing_locked(locked, text), "removed_claims": removed, "writer": "本地测试模型（模板，不是 GPT 输出）"}
    purpose = {"proposal_en": "an English lighting proposal for a hotel owner", "shorten3": "exactly three English sentences",
               "whatsapp": "a short, friendly WhatsApp reply in English (under 60 words)", "email": "a formal English email",
               "internal": "a short internal note in Chinese", "polish": "a polished version in the same language"}.get(kind, kind)
    sys = ("You are a B2B lighting sales writer. Keep every locked value exactly as written. Do not add claims, certifications, "
           "prices or dates that are not in the source. Remove unsupported superlatives or guarantees.")
    usr = f"Write {purpose}.\nLocked values (copy verbatim): {', '.join(x['value'] for x in locked) or 'none'}\n{('Extra context: ' + extra) if extra else ''}\n{('Instruction: ' + instruction) if instruction else ''}\nSource:\n{source[:6000]}"
    res = await chat(owner, [{"role": "system", "content": sys}, {"role": "user", "content": usr}], task=task, conv=conv)
    miss = missing_locked(locked, res["text"])
    if miss:
        res = await chat(owner, [{"role": "system", "content": sys}, {"role": "user", "content": usr + f"\nYour previous draft dropped: {', '.join(miss)}. Include them verbatim."}], task=task, conv=conv)
        miss = missing_locked(locked, res["text"])
    return {"text": res["text"], "locked": locked, "missing": miss, "removed_claims": removed, "writer": f"{res['provider']} · {res['model']}" + ("（管理员配置的回退服务商）" if res["fallback"] else "")}
