"""File size, extension, MIME, and magic-byte validation."""

from dataclasses import dataclass
from typing import Optional


class ValidationError(Exception):
    """Raised when an uploaded file violates size or format rules."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass(frozen=True)
class ValidatedFile:
    filename: str
    mime_type: str
    content: bytes


ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/webp",
}

EXTENSION_MIME_MAP = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def detect_magic_mime(data: bytes) -> Optional[str]:
    """Detect real MIME type solely from binary magic bytes."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_upload(
    filename: str,
    declared_mime: Optional[str],
    data: bytes,
    max_bytes: int,
) -> ValidatedFile:
    """Validate uploaded bytes against size limits and real file magic headers."""
    if not data:
        raise ValidationError(400, f"Empty file: {filename or 'unknown'}")

    if len(data) > max_bytes:
        mb = max_bytes / (1024 * 1024)
        raise ValidationError(413, f"File '{filename}' exceeds {mb:.0f} MB limit.")

    actual_mime = detect_magic_mime(data)
    if actual_mime is None or actual_mime not in ALLOWED_MIME_TYPES:
        raise ValidationError(
            415,
            f"Unsupported or invalid file content for '{filename}'. Allowed: PDF, PNG, JPG, WEBP.",
        )

    clean_declared = (declared_mime or "").split(";")[0].strip().lower()
    if clean_declared and clean_declared != "application/octet-stream":
        normalized_declared = "image/jpeg" if clean_declared == "image/jpg" else clean_declared
        if normalized_declared in ALLOWED_MIME_TYPES and normalized_declared != actual_mime:
            raise ValidationError(
                415,
                f"File header ({actual_mime}) does not match declared type ({normalized_declared}).",
            )

    return ValidatedFile(
        filename=filename or "document",
        mime_type=actual_mime,
        content=data,
    )
