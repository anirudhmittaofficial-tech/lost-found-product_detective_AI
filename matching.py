import json
import re
from datetime import datetime
from typing import Any, Dict, List, Tuple

import db
import notifications

STOPWORDS = {
    "the",
    "a",
    "an",
    "with",
    "of",
    "in",
    "on",
    "at",
    "to",
    "for",
    "and",
    "or",
    "is",
    "it",
}


def _parse_attributes(raw: Any) -> Dict[str, Any]:
    """Parse attributes from a JSON string or dict."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _tokenize(text: str, remove_stopwords: bool = False) -> set:
    """Lowercase and extract alphanumeric word tokens."""
    tokens = set(re.findall(r"[a-z0-9]+", (text or "").lower()))
    if remove_stopwords:
        tokens -= STOPWORDS
    return tokens


def _attribute_score(
    lost_attrs: Dict[str, Any], found_attrs: Dict[str, Any], reasons: List[str]
) -> float:
    """Compare category, color, and brand (50% weight). Ignore missing/null fields."""
    fields = ("category", "color", "brand")
    scores: List[float] = []

    for field in fields:
        lv = lost_attrs.get(field)
        fv = found_attrs.get(field)
        if lv is None or fv is None:
            continue
        lv_str = str(lv).strip().lower()
        fv_str = str(fv).strip().lower()
        if not lv_str or not fv_str:
            continue

        if lv_str == fv_str:
            scores.append(100.0)
            reasons.append(f"same {field} ({lv_str})")
        else:
            scores.append(0.0)
            reasons.append(f"different {field} ({lv_str} vs {fv_str})")

    if not scores:
        return 100.0
    return sum(scores) / len(scores)


def _description_score(lost_desc: str, found_desc: str, reasons: List[str]) -> float:
    """Jaccard word overlap on public_desc ignoring stopwords (15% weight)."""
    lt = _tokenize(lost_desc, remove_stopwords=True)
    ft = _tokenize(found_desc, remove_stopwords=True)
    if not lt or not ft:
        return 0.0
    union = lt | ft
    if not union:
        return 0.0
    jaccard = len(lt & ft) / len(union)
    score = jaccard * 100.0
    if score >= 30:
        reasons.append("similar description")
    return score


def _location_score(lost_loc: str, found_loc: str, reasons: List[str]) -> float:
    """Case-insensitive token overlap on location strings (20% weight)."""
    lt = _tokenize(lost_loc, remove_stopwords=False)
    ft = _tokenize(found_loc, remove_stopwords=False)
    if not lt or not ft:
        return 0.0
    if lt == ft:
        reasons.append("same location")
        return 100.0
    overlap = len(lt & ft)
    if overlap == 0:
        return 0.0
    score = (overlap / len(lt | ft)) * 100.0
    reasons.append("nearby location")
    return score


def _time_score(lost_at: str, found_at: str, reasons: List[str]) -> float:
    """Time order and proximity score (15% weight)."""
    try:
        t_lost = datetime.fromisoformat((lost_at or "").strip())
        t_found = datetime.fromisoformat((found_at or "").strip())
    except ValueError:
        reasons.append("time unknown")
        return 50.0

    diff_hours = (t_found - t_lost).total_seconds() / 3600.0
    if diff_hours < 0:
        reasons.append("found before reported loss")
        return 0.0
    if diff_hours <= 1.0:
        reasons.append("found within 1 hour")
        return 100.0
    if diff_hours >= 72.0:
        return 0.0

    score = max(0.0, 100.0 * (1.0 - (diff_hours - 1.0) / 71.0))
    if score >= 50:
        reasons.append("found soon after loss")
    return score


def score_pair(lost: Dict[str, Any], found: Dict[str, Any]) -> Tuple[int, List[str]]:
    """Score a (lost, found) pair from 0 to 100 and return (score, reasons)."""
    reasons: List[str] = []

    lost_attrs = _parse_attributes(lost.get("attributes"))
    found_attrs = _parse_attributes(found.get("attributes"))

    attr_s = _attribute_score(lost_attrs, found_attrs, reasons)
    desc_s = _description_score(
        lost.get("public_desc", ""), found.get("public_desc", ""), reasons
    )
    loc_s = _location_score(
        lost.get("location", ""), found.get("location", ""), reasons
    )
    time_s = _time_score(
        lost.get("lost_at", ""), found.get("found_at", ""), reasons
    )

    weighted = 0.50 * attr_s + 0.15 * desc_s + 0.20 * loc_s + 0.15 * time_s
    final_score = max(0, min(100, round(weighted)))
    return final_score, reasons


def match_label(score: float) -> str:
    """Return 'strong match' for >= 80, 'possible match' for 50-79."""
    return "strong match" if score >= 80 else "possible match"


def find_candidates(item_kind: str, item_id: int) -> List[Dict[str, Any]]:
    """Score an item against all open opposite-type items, keeping top 5 with score >= 50."""
    target = db.get_item(item_kind, item_id)
    if not target:
        return []

    opposite_items = (
        db.get_open_found() if item_kind == "lost" else db.get_open_lost()
    )

    candidates: List[Dict[str, Any]] = []
    for other in opposite_items:
        lost_item = target if item_kind == "lost" else other
        found_item = other if item_kind == "lost" else target

        score, reasons = score_pair(lost_item, found_item)
        if score >= 50:
            candidates.append(
                {
                    "lost_id": lost_item["id"],
                    "found_id": found_item["id"],
                    "score": score,
                    "label": match_label(score),
                    "reasons": reasons,
                }
            )

    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates[:5]


def run_matching_for(item_kind: str, item_id: int) -> List[Dict[str, Any]]:
    """Find candidates, persist them with save_match, and mark items MATCHED if score >= 80."""
    candidates = find_candidates(item_kind, item_id)
    has_strong = False

    for c in candidates:
        db.save_match(c["lost_id"], c["found_id"], c["score"], c["reasons"])
        if c["score"] >= 80:
            has_strong = True
            notifications.set_status("lost", c["lost_id"], "MATCHED")
            notifications.set_status("found", c["found_id"], "MATCHED")
            lost_item = db.get_item("lost", c["lost_id"])
            found_item = db.get_item("found", c["found_id"])
            if lost_item and found_item:
                notifications.notify_match(
                    lost_item["owner"],
                    found_item["finder"],
                    lost_item["public_desc"],
                    c["score"],
                )

    if has_strong:
        notifications.set_status(item_kind, item_id, "MATCHED")

    return candidates
