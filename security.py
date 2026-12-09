import json
import os
import re
from typing import Any, Dict, Optional, Tuple

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB

SENSITIVE_KEYWORDS = (
    "id card",
    "aadhar",
    "pan card",
    "passport",
    "driving licence",
    "atm",
    "credit card",
    "debit card",
    "sim",
    "phone",
    "wallet",
)


def sanitize_filename(filename: str) -> str:
    """Strip a filename to safe alphanumeric, dot, underscore, and hyphen characters."""
    base = os.path.basename(filename or "upload")
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned or "upload"


def validate_upload(file: Any) -> Tuple[bool, str, Optional[bytes], str, str]:
    """Validate uploaded file by magic bytes (JPEG/PNG), size (<= 5 MB), and non-empty.

    Returns (ok, error_message, image_bytes, mime_type, safe_filename).
    """
    if file is None:
        return True, "", None, "", ""

    safe_name = sanitize_filename(getattr(file, "name", "upload"))
    if hasattr(file, "getvalue"):
        data = file.getvalue()
    else:
        data = file.read()

    if not data:
        return False, "Uploaded file is empty.", None, "", safe_name

    if len(data) > MAX_UPLOAD_BYTES:
        return False, "Image is too large. Maximum allowed size is 5 MB.", None, "", safe_name

    if data.startswith(b"\xff\xd8\xff"):
        return True, "", data, "image/jpeg", safe_name
    if data.startswith(b"\x89PNG\r\n\x1a\n") or data.startswith(b"\x89PNG"):
        return True, "", data, "image/png", safe_name

    return False, "Invalid image file. Only real JPG or PNG files are allowed.", None, "", safe_name


def is_sensitive(attributes: Any, public_desc: str) -> bool:
    """Return True if category or public_desc contains sensitive-item keywords."""
    attrs: Dict[str, Any] = {}
    if isinstance(attributes, dict):
        attrs = attributes
    elif isinstance(attributes, str) and attributes.strip():
        try:
            parsed = json.loads(attributes)
            if isinstance(parsed, dict):
                attrs = parsed
        except json.JSONDecodeError:
            attrs = {}

    category = str(attrs.get("category", "") or "").lower()
    desc = (public_desc or "").lower()
    combined = f"{category} {desc}"
    return any(kw in combined for kw in SENSITIVE_KEYWORDS)


def clean_text(value: str, max_len: int = 500) -> str:
    """Trim whitespace, remove control characters, and truncate to max_len."""
    if not value:
        return ""
    no_ctrl = re.sub(r"[\x00-\x1f\x7f]", " ", str(value))
    return no_ctrl.strip()[:max_len]


def has_html_tags(value: str) -> bool:
    """Return True if value contains '<' or '>'."""
    return "<" in (value or "") or ">" in (value or "")
