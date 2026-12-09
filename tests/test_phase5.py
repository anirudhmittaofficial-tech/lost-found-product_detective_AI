import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agents
import db
import orchestrator
import verification
import visibility


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Use an isolated temporary SQLite database for each test."""
    test_db_path = tmp_path / "test_phase5.db"
    monkeypatch.setattr(db, "DB_PATH", test_db_path)
    db.init_db()
    return test_db_path


def test_non_owner_cannot_see_owner_name_or_secret_details(temp_db):
    token, token_hash = visibility.generate_owner_token()
    fid = db.save_found(
        "FinderBob",
        "Black wallet",
        "Secret transit card 1234",
        {"category": "wallet"},
        "Library",
        "2026-12-09T10:00:00",
        owner_hash=token_hash,
    )
    record = db.get_item("found", fid)

    assert visibility.can_see_owner("wrong-token", record) is False
    assert visibility.can_see_secret("wrong-token", record) is False
    sanitized = visibility.sanitize_item_for_viewer("wrong-token", record)
    assert "finder" not in sanitized
    assert "secret_details" not in sanitized


def test_owner_with_correct_token_can_see_own_report(temp_db):
    token, token_hash = visibility.generate_owner_token()
    lid = db.save_lost(
        "AliceOwner",
        "Black wallet",
        {"category": "wallet"},
        "Library",
        "2026-12-09T09:00:00",
        owner_hash=token_hash,
    )
    record = db.get_item("lost", lid)

    assert visibility.can_see_owner(token, record) is True
    sanitized = visibility.sanitize_item_for_viewer(token, record)
    assert sanitized["owner"] == "AliceOwner"
    assert sanitized["is_owner"] is True


def test_token_stored_as_hash_not_plaintext(temp_db):
    token, token_hash = visibility.generate_owner_token()
    lid = db.save_lost(
        "Alice",
        "Keys",
        {},
        "Park",
        "2026-12-09T09:00:00",
        owner_hash=token_hash,
    )
    record = db.get_item("lost", lid)
    assert record["owner_hash"] != token
    assert record["owner_hash"] == visibility.hash_token(token)


def test_third_submission_by_same_claimant_is_blocked(temp_db, monkeypatch):
    fid = db.save_found("Finder", "Wallet", "Blue card", {}, "Library", "10:00")
    db.set_found_status(fid, "MATCHED", 0)
    lid = db.save_lost("Owner", "Wallet", {}, "Library", "09:30")
    cid = db.save_claim(fid, lid)

    mock_model = MagicMock()
    mock_resp = MagicMock()
    mock_resp.text = json.dumps(
        [
            {"correct": False, "reason": "no"},
            {"correct": False, "reason": "no"},
            {"correct": False, "reason": "no"},
        ]
    )
    mock_model.generate_content.return_value = mock_resp
    monkeypatch.setattr(verification.agents, "_get_model", lambda: mock_model)

    r1 = verification.submit_claim_answers(cid, fid, ["a", "b", "c"], "Blue card")
    assert r1["outcome"] != "BLOCKED"
    r2 = verification.submit_claim_answers(cid, fid, ["a", "b", "c"], "Blue card")
    assert r2["outcome"] != "BLOCKED"
    r3 = verification.submit_claim_answers(cid, fid, ["a", "b", "c"], "Blue card")
    assert r3["outcome"] == "BLOCKED"


def test_claim_older_than_24_hours_expires_and_other_proceeds(temp_db):
    fid = db.save_found("Finder", "Wallet", "Blue card", {}, "Library", "10:00")
    db.set_found_status(fid, "MATCHED", 0)

    lid1 = db.save_lost("Unresponsive", "Wallet", {}, "Library", "09:00")
    cid1 = db.save_claim(fid, lid1)
    old_ts = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    with db.get_conn() as conn:
        conn.execute("UPDATE claims SET created_at = ? WHERE id = ?", (old_ts, cid1))
        conn.commit()

    lid2 = db.save_lost("Responsive", "Wallet", {}, "Library", "09:15")
    cid2 = db.save_claim(fid, lid2)
    db.update_claim(cid2, 90.0, "PENDING", ["a", "b", "c"], ["q1", "q2", "q3"])

    res = verification.decide_competing_claims(fid)
    assert res["outcome"] == "VERIFIED"
    assert res["winner_claim_id"] == cid2

    claims = {c["id"]: c for c in db.get_claims_for_found(fid)}
    assert claims[cid1]["status"] == "EXPIRED"
    assert claims[cid2]["status"] == "VERIFIED"


def test_submissions_after_verified_are_blocked(temp_db):
    fid = db.save_found("Finder", "Wallet", "Blue card", {}, "Library", "10:00")
    db.set_found_status(fid, "MATCHED", 0)
    lid = db.save_lost("Owner", "Wallet", {}, "Library", "09:30")
    cid = db.save_claim(fid, lid)
    db.update_claim(cid, 90.0, "PENDING", ["a", "b", "c"], ["q1", "q2", "q3"])

    res1 = verification.decide_competing_claims(fid)
    assert res1["outcome"] == "VERIFIED"

    res2 = verification.submit_claim_answers(cid, fid, ["a", "b", "c"], "Blue card")
    assert res2["outcome"] == "BLOCKED"


def test_question_sharing_3_or_more_words_with_public_desc_rejected():
    public_desc = "black leather wallet with silver zipper"
    leaked_q = "Does the black leather wallet have a silver zipper?"
    assert agents.has_public_leakage(leaked_q, public_desc) is True

    filtered = agents.filter_leaked_questions(
        [leaked_q, "What card is inside?", "Any initials?"],
        public_desc,
        "Blue transit card, initials AM, scratch on corner",
    )
    assert leaked_q not in filtered
    assert len(filtered) == 3


def test_withdrawing_found_item_cancels_open_claims_and_hides_finder_name(temp_db):
    fid = db.save_found("SecretFinder", "Wallet", "Blue card", {}, "Library", "10:00")
    db.set_found_status(fid, "MATCHED", 0)
    lid = db.save_lost("Alice", "Wallet", {}, "Library", "09:30")
    cid = db.save_claim(fid, lid)

    res = orchestrator.handle_event("finder_withdrew", {"found_id": fid})
    assert res["status"] == "OK"
    assert db.get_item("found", fid)["status"] == "CLOSED"
    assert db.get_claims_for_found(fid)[0]["status"] == "CANCELLED"

    notifs = db.get_notifications("Alice")
    assert len(notifs) == 1
    assert "SecretFinder" not in notifs[0]["message"]
    assert "no longer available" in notifs[0]["message"].lower()


def test_running_found_saved_twice_does_not_duplicate_matches(temp_db):
    lid = db.save_lost(
        "Alice",
        "black leather wallet",
        {"category": "wallet", "color": "black", "brand": "bellroy"},
        "Library",
        "2026-12-09T10:00:00",
    )
    fid = db.save_found(
        "Bob",
        "black leather wallet",
        "Blue card",
        {"category": "wallet", "color": "black", "brand": "bellroy"},
        "Library",
        "2026-12-09T10:20:00",
    )

    orchestrator.handle_event("found_saved", {"item_id": fid})
    orchestrator.handle_event("found_saved", {"item_id": fid})

    matches = db.get_matches_for_found(fid)
    assert len(matches) == 1
