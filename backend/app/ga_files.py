"""Agent file storage (uploads and versioned artifacts, owner-scoped) and document reading with locations.

PDF text is located by page, DOCX by heading / paragraph, XLSX by sheet + cell, CSV by row. Scanned PDFs without a text
layer need OCR; when OCR is not installed the file is reported as such instead of guessed.
"""
import csv
import hashlib
import io
import json
import mimetypes
from pathlib import Path
from typing import Any
from .config import settings
from .ga_llm import q

MAX_BYTES = 20 * 1024 * 1024
DOC_TYPES = {".pdf", ".docx", ".txt", ".csv", ".xlsx", ".md"}
IMG_TYPES = {".jpg", ".jpeg", ".png", ".webp"}


class FileProblem(Exception):
    pass


def root(owner: str) -> Path:
    safe = "".join(ch for ch in owner if ch.isalnum() or ch in "-_") or "user"
    p = Path(settings.upload_dir) / "agent" / safe
    p.mkdir(parents=True, exist_ok=True)
    return p


def save(owner: str, name: str, data: bytes, kind: str, *, mime: str = "", deliverable_key: str = "", parent: int | None = None,
         task_id: int | None = None, conv: int | None = None, meta: dict | None = None) -> dict[str, Any]:
    if len(data) > MAX_BYTES:
        raise FileProblem(f"{name}：超过 20 MB 上限")
    mime = mime or mimetypes.guess_type(name)[0] or "application/octet-stream"
    sha = hashlib.sha256(data).hexdigest()
    version = 1
    if deliverable_key and task_id:
        prev = q("SELECT MAX(version) AS v FROM agent_files WHERE task_id=%s AND deliverable_key=%s", (task_id, deliverable_key), one=True)
        version = (prev["v"] or 0) + 1
    row = q("""INSERT INTO agent_files (owner, kind, name, mime, size, sha256, path, deliverable_key, version, parent_file_id, task_id, conversation_id, meta_json)
               VALUES (%s,%s,%s,%s,%s,%s,'',%s,%s,%s,%s,%s,%s::jsonb) RETURNING *""",
            (owner, kind, name[:200], mime, len(data), sha, deliverable_key, version, parent, task_id, conv, json.dumps(meta or {}, ensure_ascii=False)), one=True)
    path = root(owner) / f"{row['id']}{Path(name).suffix.lower()[:8]}"
    path.write_bytes(data)
    q("UPDATE agent_files SET path=%s WHERE id=%s", (str(path), row["id"]))
    row["path"] = str(path)
    return row


def get(owner: str, file_id: int) -> dict[str, Any]:
    """Owner-only access. Raises PermissionError for anyone else (the API answers 404 so ids cannot be probed)."""
    row = q("SELECT * FROM agent_files WHERE id=%s", (int(file_id),), one=True)
    if not row or row["owner"] != owner:
        raise PermissionError("文件不存在或无权访问")
    return row


def data(row: dict[str, Any]) -> bytes:
    return Path(row["path"]).read_bytes()


def public(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row[k] for k in ("id", "kind", "name", "mime", "size", "deliverable_key", "version", "parent_file_id", "task_id", "meta_json")} | {
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None}


def read_document(row: dict[str, Any]) -> dict[str, Any]:
    """Text with locations. Returns {'type', 'parts': [{'ref','text'}], 'sheets': {...}, 'warnings': [...]}."""
    name, ext = row["name"], Path(row["name"]).suffix.lower()
    raw = data(row)
    if ext in IMG_TYPES:
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        return {"type": "image", "parts": [], "sheets": {}, "warnings": [], "image": {"width": im.width, "height": im.height, "mode": im.mode, "format": im.format}}
    if ext not in DOC_TYPES:
        raise FileProblem(f"{name}：不支持的格式 {ext or '（无扩展名）'}，支持 PDF、DOCX、TXT、CSV、XLSX 和 JPG/PNG/WebP 图片")
    out: dict[str, Any] = {"type": ext[1:], "parts": [], "sheets": {}, "warnings": []}
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw))
            empty = 0
            for i, page in enumerate(reader.pages, 1):
                text = (page.extract_text() or "").strip()
                if not text:
                    empty += 1
                out["parts"].append({"ref": f"第 {i} 页", "text": text})
            if empty and empty == len(reader.pages):
                import shutil
                out["warnings"].append(f"{name}：没有文字层，像是扫描件；" + ("可用 OCR 识别" if shutil.which("tesseract") else "服务器未安装 OCR，无法识别"))
        elif ext == ".docx":
            import docx
            d = docx.Document(io.BytesIO(raw))
            section, buf = "正文", []
            for p in d.paragraphs:
                if p.style is not None and p.style.name.lower().startswith("heading") and p.text.strip():
                    if buf:
                        out["parts"].append({"ref": f"章节「{section}」", "text": "\n".join(buf)})
                    section, buf = p.text.strip()[:60], []
                elif p.text.strip():
                    buf.append(p.text.strip())
            if buf:
                out["parts"].append({"ref": f"章节「{section}」", "text": "\n".join(buf)})
            for ti, t in enumerate(d.tables, 1):
                out["parts"].append({"ref": f"表格 {ti}", "text": "\n".join(" | ".join(c.text.strip() for c in r.cells) for r in t.rows)})
        elif ext in (".txt", ".md"):
            text = raw.decode("utf-8", errors="replace")
            for i, chunk in enumerate([text[k:k + 3000] for k in range(0, len(text), 3000)] or [""], 1):
                out["parts"].append({"ref": f"第 {i} 段", "text": chunk})
        elif ext == ".csv":
            rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig", errors="replace"))))
            out["sheets"]["CSV"] = {"rows": rows[:2000], "ref_prefix": "第 {r} 行"}
            out["parts"].append({"ref": "CSV", "text": "\n".join(",".join(r) for r in rows[:200])})
        elif ext == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
            for ws in wb.worksheets:
                rows = [[c for c in r] for r in ws.iter_rows(values_only=True)][:5000]
                out["sheets"][ws.title] = {"rows": rows}
                out["parts"].append({"ref": f"工作表「{ws.title}」", "text": "\n".join(" | ".join("" if v is None else str(v) for v in r) for r in rows[:100])})
    except FileProblem:
        raise
    except Exception as exc:
        raise FileProblem(f"{name}：无法读取（{type(exc).__name__}: {str(exc)[:120]}）")
    return out
