from typing import Any, Dict

import db
import matching
import notifications
import verification


def handle_event(event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Single entry point for workflow events.

    Supported event_type values:
    - lost_saved: {"item_id": int}
    - found_saved: {"item_id": int}
    - claim_submitted: {"claim_id": int, "found_id": int, "answers": list, "secret_details": str}
    - handover_requested: {"found_id": int}
    - handover_redeemed: {"found_id": int, "code": str}
    - finder_withdrew: {"found_id": int}
    """
    item_ref = str(
        payload.get("item_id")
        or payload.get("found_id")
        or payload.get("claim_id")
        or ""
    )

    try:
        if event_type == "lost_saved":
            matches = matching.run_matching_for("lost", payload["item_id"])
            return {"status": "OK", "matches": matches}

        if event_type == "found_saved":
            matches = matching.run_matching_for("found", payload["item_id"])
            return {"status": "OK", "matches": matches}

        if event_type == "claim_submitted":
            result = verification.submit_claim_answers(
                payload["claim_id"],
                payload["found_id"],
                payload["answers"],
                payload["secret_details"],
            )
            return {"status": "OK", "result": result}

        if event_type == "handover_requested":
            code = notifications.issue_handover_code(payload["found_id"])
            return {"status": "OK", "code": code}

        if event_type == "handover_redeemed":
            redeemed = notifications.redeem_handover_code(
                payload["found_id"], payload["code"]
            )
            return {"status": "OK", "redeemed": redeemed}

        if event_type == "finder_withdrew":
            found_id = payload["found_id"]
            claims = db.get_claims_for_found(found_id)
            notifications.set_status("found", found_id, "CLOSED")
            db.cancel_open_claims(found_id)
            for c in claims:
                if c["status"] in ("PENDING", "ESCALATED"):
                    lost_item = db.get_item("lost", c["lost_id"])
                    if lost_item and lost_item.get("owner"):
                        db.add_notification(
                            lost_item["owner"],
                            "The item is no longer available.",
                        )
            db.log_audit("finder_withdrew", str(found_id), "Found item closed by finder.")
            return {"status": "OK"}

        raise ValueError(f"Unknown event_type: {event_type}")
    except Exception as exc:
        db.log_audit(event_type, item_ref, f"NEEDS_REVIEW: {exc}")
        return {"status": "NEEDS_REVIEW", "error": str(exc)}
