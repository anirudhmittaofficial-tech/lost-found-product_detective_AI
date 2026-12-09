import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db
import notifications


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Use an isolated temporary SQLite database for each test."""
    test_db_path = tmp_path / "test_handover.db"
    monkeypatch.setattr(db, "DB_PATH", test_db_path)
    db.init_db()
    return test_db_path


def test_code_issued_once_for_verified_item_second_returns_none(temp_db):
    fid = db.save_found("Finder", "Black wallet", "Blue card", {}, "Library", "10:00")
    db.set_found_status(fid, "VERIFIED", 1)

    code1 = notifications.issue_handover_code(fid)
    assert code1 is not None
    assert len(code1) == 6
    assert code1.isalnum() and code1.isupper()

    code2 = notifications.issue_handover_code(fid)
    assert code2 is None


def test_code_not_issued_for_non_verified_item(temp_db):
    fid = db.save_found("Finder", "Black wallet", "Blue card", {}, "Library", "10:00")
    assert notifications.issue_handover_code(fid) is None


def test_wrong_code_returns_false(temp_db):
    fid = db.save_found("Finder", "Black wallet", "Blue card", {}, "Library", "10:00")
    db.set_found_status(fid, "VERIFIED", 1)
    notifications.issue_handover_code(fid)

    assert notifications.redeem_handover_code(fid, "WRONG1") is False


def test_correct_code_returns_true_once_second_redeem_false(temp_db):
    fid = db.save_found("Finder", "Black wallet", "Blue card", {}, "Library", "10:00")
    db.set_found_status(fid, "VERIFIED", 1)
    code = notifications.issue_handover_code(fid)

    assert notifications.redeem_handover_code(fid, code) is True
    assert db.get_item("found", fid)["status"] == "RETURNED"
    assert notifications.redeem_handover_code(fid, code) is False


def test_illegal_transition_raises_value_error(temp_db):
    fid = db.save_found("Finder", "Black wallet", "Blue card", {}, "Library", "10:00")
    with pytest.raises(ValueError):
        notifications.set_status("found", fid, "RETURNED")


def test_strong_match_notification_excludes_finder_name(temp_db):
    notifications.notify_match("Alex", "SecretFinderName", "Black leather wallet", 85)
    notifs = db.get_notifications("Alex")
    assert len(notifs) == 1
    assert "SecretFinderName" not in notifs[0]["message"]
    assert "strong match" in notifs[0]["message"].lower()
