import hashlib
import json
import secrets
from typing import Any, Dict, Tuple


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest of an access token."""
    return hashlib.sha256((token or "").strip().encode("utf-8")).hexdigest()


def generate_owner_token() -> Tuple[str, str]:
    """Generate a new (plain_token, sha256_hash) pair."""
    token = secrets.token_urlsafe(8)
    return token, hash_token(token)


def can_see_owner(viewer_token: str, record: Dict[str, Any]) -> bool:
    """Return True if viewer_token matches the record's stored owner_hash."""
    if not viewer_token or not record:
        return False
    stored_hash = (record.get("owner_hash") or "").strip()
    if not stored_hash:
        return False
    return secrets.compare_digest(hash_token(viewer_token), stored_hash)


def can_see_secret(viewer_token: str, record: Dict[str, Any]) -> bool:
    """Secret details are never shown publicly to any visitor."""
    return False


def can_see_matches(viewer_token: str, lost_record: Dict[str, Any]) -> bool:
    """Matches are visible only to the lost owner who unlocks the report."""
    return can_see_owner(viewer_token, lost_record)


can_see_match = can_see_matches


def can_see_claimants(viewer_token: str, found_record: Dict[str, Any]) -> bool:
    """Found-item claimant lists are visible only to the finder's token."""
    return can_see_owner(viewer_token, found_record)


def sanitize_item_for_viewer(
    viewer_token: str, record: Dict[str, Any]
) -> Dict[str, Any]:
    """Return only public fields for non-owners, or full non-secret details for owners."""
    attrs = {}
    raw_attrs = record.get("attributes")
    if isinstance(raw_attrs, str) and raw_attrs.strip():
        try:
            attrs = json.loads(raw_attrs)
        except json.JSONDecodeError:
            attrs = {}
    elif isinstance(raw_attrs, dict):
        attrs = raw_attrs

    public_view = {
        "id": record.get("id"),
        "public_desc": record.get("public_desc", ""),
        "category": attrs.get("category", ""),
        "location": record.get("location", ""),
        "date": record.get("lost_at") or record.get("found_at") or "",
        "status": record.get("status", ""),
    }

    if can_see_owner(viewer_token, record):
        if "owner" in record:
            public_view["owner"] = record["owner"]
        if "finder" in record:
            public_view["finder"] = record["finder"]
        public_view["is_owner"] = True
    else:
        public_view["is_owner"] = False

    return public_view
