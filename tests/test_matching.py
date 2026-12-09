import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matching


def _make_item(
    category="wallet",
    color="black",
    brand="bellroy",
    public_desc="black leather wallet with card slots",
    location="Central Library 2nd Floor",
    lost_at="2026-12-09T10:00:00",
    found_at="2026-12-09T10:30:00",
):
    attrs = {}
    if category is not None:
        attrs["category"] = category
    if color is not None:
        attrs["color"] = color
    if brand is not None:
        attrs["brand"] = brand
    return {
        "attributes": json.dumps(attrs),
        "public_desc": public_desc,
        "location": location,
        "lost_at": lost_at,
        "found_at": found_at,
    }


def test_identical_attributes_nearby_location_close_time_scores_at_least_80():
    lost = _make_item()
    found = _make_item(location="Central Library 2nd Floor", found_at="2026-12-09T10:30:00")
    score, reasons = matching.score_pair(lost, found)
    assert score >= 80
    assert any("same category" in r for r in reasons)


def test_different_color_scores_lower_than_identical_pair():
    lost = _make_item(color="black")
    found_same = _make_item(color="black")
    found_diff = _make_item(color="red")

    score_same, _ = matching.score_pair(lost, found_same)
    score_diff, reasons_diff = matching.score_pair(lost, found_diff)

    assert score_diff < score_same
    assert any("different color" in r for r in reasons_diff)


def test_found_before_loss_adds_reason_and_scores_zero_on_time():
    lost = _make_item(lost_at="2026-12-09T12:00:00")
    found = _make_item(found_at="2026-12-09T09:00:00")

    reasons = []
    time_s = matching._time_score(lost["lost_at"], found["found_at"], reasons)
    assert time_s == 0.0
    assert "found before reported loss" in reasons

    score, pair_reasons = matching.score_pair(lost, found)
    assert "found before reported loss" in pair_reasons
    assert 0 <= score <= 100


def test_missing_attributes_not_penalized():
    lost_full = _make_item(category="wallet", color="black", brand="bellroy")
    found_full = _make_item(category="wallet", color="black", brand="bellroy")
    score_full, _ = matching.score_pair(lost_full, found_full)

    lost_missing = _make_item(category=None, color=None, brand=None)
    found_missing = _make_item(category=None, color=None, brand=None)
    score_missing, _ = matching.score_pair(lost_missing, found_missing)

    assert score_missing >= score_full


def test_score_always_between_0_and_100():
    lost = _make_item(category="keys", color="silver", brand="yale", public_desc="house keys", location="Park")
    found = _make_item(category="bag", color="blue", brand="nike", public_desc="sports backpack", location="Mall", found_at="2026-12-01T08:00:00")
    score, _ = matching.score_pair(lost, found)
    assert 0 <= score <= 100
