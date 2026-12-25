"""Download Tokyo deep-research PDF & photos into Guangzhou ERP local storage."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import sys
import tempfile
import urllib.request

RESEARCH_DIR = Path(os.environ.get("GZ_RESEARCH_DIR", "/www/server/artdon_runtime/new_erp/customer-research"))
MAX_PDF_BYTES = 25 * 1024 * 1024
MAX_IMG_BYTES = 8 * 1024 * 1024
_IMG_RE = re.compile(r"(?:[cpg]|sv|gp|gm)\d{1,3}\.jpg")


def _fetch_bytes(url: str, sync_token: str, max_bytes: int, timeout: int = 30) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"X-Sync-Token": sync_token, "User-Agent": "ArtdonGzCrmSync/1.0"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"payload exceeds {max_bytes} bytes")
    return data


def _write_atomic(storage_key: str, ext: str, data: bytes) -> None:
    RESEARCH_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(RESEARCH_DIR, 0o755)
    target = RESEARCH_DIR / f"{storage_key}.{ext}"
    if target.is_file() and not target.is_symlink() and target.stat().st_size == len(data):
        return
    fd, tmp_name = tempfile.mkstemp(prefix=".res-", suffix=f".{ext}", dir=str(RESEARCH_DIR))
    try:
        with os.fdopen(fd, "wb") as fp:
            fp.write(data)
            fp.flush()
            os.fsync(fp.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _store_blob(lead_id: int, source_name: str, ext: str, data: bytes) -> tuple[str, str]:
    content_sha = hashlib.sha256(data).hexdigest()
    storage_key = hashlib.sha256(f"lead:{lead_id}:{source_name}:{content_sha}".encode("utf-8")).hexdigest()
    _write_atomic(storage_key, ext, data)
    return storage_key, content_sha


def download_lead_research_media(tokyo_api: str, sync_token: str, lead: dict) -> list[dict]:
    """Pull PDF and research photos from Tokyo API into RESEARCH_DIR and return local manifest."""
    lid = int(lead["id"])
    base = tokyo_api.rstrip("/")
    local_files: list[dict] = []

    if lead.get("has_pdf"):
        try:
            pdf = _fetch_bytes(f"{base}/erp/leads/{lid}/dossier.pdf", sync_token, MAX_PDF_BYTES, timeout=45)
            if not pdf.startswith(b"%PDF-"):
                raise ValueError("invalid PDF magic bytes")
            key, sha = _store_blob(lid, "pdf", "pdf", pdf)
            local_files.append({
                "file_kind": "pdf",
                "source_name": "dossier.pdf",
                "caption": f"{lead.get('name', '')} A4背调报告"[:240],
                "meta": {},
                "storage_key": key,
                "sha256": sha,
                "mime_type": "application/pdf",
                "byte_size": len(pdf),
                "sort_order": 0,
            })
        except Exception as exc:
            print(f"[gz-crm-sync] lead#{lid} pdf skip: {str(exc)[:140]}", file=sys.stderr, flush=True)

    for idx, item in enumerate(lead.get("research_media") or []):
        if not isinstance(item, dict):
            continue
        name = str(item.get("source_name") or "").strip()
        if not _IMG_RE.fullmatch(name):
            continue
        try:
            raw = _fetch_bytes(f"{base}/erp/leads/{lid}/research-image/{name}", sync_token, MAX_IMG_BYTES, timeout=25)
            if not raw.startswith(b"\xff\xd8\xff"):
                raise ValueError("invalid JPEG magic bytes")
            key, sha = _store_blob(lid, name, "jpg", raw)
            local_files.append({
                "file_kind": str(item.get("file_kind") or "other"),
                "source_name": name,
                "caption": str(item.get("caption") or "")[:240],
                "meta": item.get("meta") if isinstance(item.get("meta"), dict) else {},
                "storage_key": key,
                "sha256": sha,
                "mime_type": "image/jpeg",
                "byte_size": len(raw),
                "sort_order": int(item.get("sort_order") if item.get("sort_order") is not None else idx + 1) + 1,
            })
        except Exception as exc:
            print(f"[gz-crm-sync] lead#{lid} img {name} skip: {str(exc)[:120]}", file=sys.stderr, flush=True)

    return local_files
