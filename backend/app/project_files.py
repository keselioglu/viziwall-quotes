"""Shared helpers for project document uploads/downloads (approval proofs, invoices, payment proofs)
and quotation drawing images."""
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


MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}


def detect_image_type(content: bytes) -> Optional[str]:
    """MIME type from the file's magic bytes, or None if it is not a PNG/JPEG/GIF/WEBP image."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"GIF87a") or content.startswith(b"GIF89a"):
        return "image/gif"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def read_validated_image(file: UploadFile) -> ValidatedUpload:
    """Read an uploaded image (PNG/JPEG/GIF/WEBP, max 10 MB). The content type comes from the file's
    magic bytes, never from what the client sent. SVG/HEIC and anything else are refused (400)."""
    filename = _clean_filename(file.filename)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if not filename or ext not in ALLOWED_IMAGE_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_IMAGE_EXTENSIONS))
        raise HTTPException(status_code=400, detail=f"File type not allowed. Allowed types: {allowed}")

    content = file.file.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File is too large. The maximum size is {MAX_IMAGE_BYTES // (1024 * 1024)} MB.",
        )
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty")

    content_type = detect_image_type(content)
    if content_type is None:
        raise HTTPException(status_code=400, detail="The file is not a valid PNG, JPEG, GIF or WEBP image")
    return ValidatedUpload(filename=filename, content_type=content_type, content=content)


def attachment_disposition(filename: str) -> str:
    """Content-Disposition header that always downloads (never inline), with an ASCII fallback
    filename plus the RFC 5987 UTF-8 form for non-ASCII (e.g. Turkish) names."""
    ascii_name = unicodedata.normalize("NFKD", filename).encode("ascii", "ignore").decode("ascii")
    ascii_name = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\;' else "_" for ch in ascii_name).strip()
    if not ascii_name or ascii_name.startswith("."):
        ascii_name = "download" + (ascii_name if ascii_name.startswith(".") else "")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename, safe='')}"
