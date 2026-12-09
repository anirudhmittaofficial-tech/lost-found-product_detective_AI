import secrets
import string
from typing import Optional

import db

ALLOWED_TRANSITIONS = {
    "REPORTED": {"MATCHED", "CLOSED", "SECURITY_DESK"},
    "MATCHED": {"MULTIPLE_CLAIMANTS", "VERIFIED", "CLOSED"},
    "MULTIPLE_CLAIMANTS": {"VERIFIED", "ESCALATED", "CLOSED"},
    "ESCALATED": {"VERIFIED", "CLOSED"},
    "VERIFIED": {"RETURNED", "CLOSED"},
}


def set_status(kind: str, item_id: int, new_status: str) -> None:
    """Enforce allowed status transitions for lost or found items."""
    item = db.get_item(kind, item_id)
    if not item:
        raise ValueError(f"{kind} item #{item_id} not found.")

    current = item["status"]
    if current == new_status:
        return

    allowed = ALLOWED_TRANSITIONS.get(current, set())
    if new_status not in allowed:
        raise ValueError(
            f"Illegal status transition for {kind} #{item_id}: {current} -> {new_status}"
        )

    db.update_item_status(kind, item_id, new_status)


def notify_match(
    lost_owner: str, found_finder: str, item_desc: str, score: float
) -> None:
    """Notify the lost owner when a strong match (score >= 80) is found.

    Never includes the finder's name, contact details, or secret details.
    """
    if score < 80 or not lost_owner:
        return
    msg = (
        f"A strong match ({int(round(score))}%) was found for your lost item "
        f"({item_desc[:50]}). Please check the Matches page."
    )
    db.add_notification(lost_owner, msg)


def notify_verification(user: str, outcome: str) -> None:
    """Notify a user when their claim is verified, rejected, or escalated."""
    if not user:
        return
    norm = outcome.strip().lower()
    if norm == "verified":
        msg = "Your claim has been verified! Head to the Handover page to get your code."
    elif norm == "escalated":
        msg = "Your claim has been escalated for admin review."
    elif norm == "rejected":
        msg = "Your claim was rejected after verification."
    else:
        return
    db.add_notification(user, msg)


def issue_handover_code(found_id: int) -> Optional[str]:
    """Issue a one-time 6-character uppercase alphanumeric code for a VERIFIED item."""
    item = db.get_item("found", found_id)
    if not item:
        return None
    if item["status"] != "VERIFIED":
        return None
    if item.get("code_used"):
        return None
    if item.get("handover_code"):
        return None

    alphabet = string.ascii_uppercase + string.digits
    code = "".join(secrets.choice(alphabet) for _ in range(6))
    db.set_handover_code(found_id, code)
    return code


def redeem_handover_code(found_id: int, code: str) -> bool:
    """Redeem a handover code, marking it used and moving the item to RETURNED."""
    item = db.get_item("found", found_id)
    if not item:
        return False
    stored_code = item.get("handover_code") or ""
    if not stored_code or item.get("code_used"):
        return False

    if not secrets.compare_digest(stored_code, (code or "").strip().upper()):
        return False

    db.mark_handover_code_used(found_id)
    set_status("found", found_id, "RETURNED")
    return True
