"""Shared helpers for project document uploads/downloads (approval proofs, invoices, payment proofs)."""
import unicodedata
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote

from fastapi import HTTPException, UploadFile

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB
ALLOWED_EXTENSIONS = {
    "pdf", "png", "jpg", "jpeg", "gif", "webp", "heic", "eml", "msg", "txt", "doc", "docx",
}


@dataclass
class ValidatedUpload:
    filename: str
    content_type: Optional[str]
    content: bytes


def _clean_filename(raw: Optional[str]) -> str:
    """Keep only the base name: drop any directory part and control characters."""
    name = (raw or "").replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C").strip()
    return name


def read_validated_upload(file: UploadFile) -> ValidatedUpload:
    """Read an uploaded file and check its name, extension and size. Raises HTTPException on failure."""
    filename = _clean_filename(file.filename)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if not filename or ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise HTTPException(status_code=400, detail=f"File type not allowed. Allowed types: {allowed}")

    # Read one byte past the limit so an oversized file is detected without reading all of it.
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File is too large. The maximum size is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty")

    return ValidatedUpload(filename=filename, content_type=file.content_type or None, content=content)


def attachment_disposition(filename: str) -> str:
    """Content-Disposition header that always downloads (never inline), with an ASCII fallback
    filename plus the RFC 5987 UTF-8 form for non-ASCII (e.g. Turkish) names."""
    ascii_name = unicodedata.normalize("NFKD", filename).encode("ascii", "ignore").decode("ascii")
    ascii_name = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\;' else "_" for ch in ascii_name).strip()
    if not ascii_name or ascii_name.startswith("."):
        ascii_name = "download" + (ascii_name if ascii_name.startswith(".") else "")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename, safe='')}"
