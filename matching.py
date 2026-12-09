from typing import Any, Dict, List

import agents
import db


def compute_heuristic_score(
    lost_item: Dict[str, Any], found_item: Dict[str, Any]
) -> float:
    """Compute a 0-100 heuristic similarity score between a lost and found item."""
    score = 0.0

    lost_cat = (lost_item.get("category") or "").strip().lower()
    found_cat = (found_item.get("category") or "").strip().lower()
    if lost_cat and found_cat and lost_cat == found_cat:
        score += 25.0

    lost_color = (lost_item.get("color") or "").strip().lower()
    found_color = (found_item.get("color") or "").strip().lower()
    if lost_color and found_color and (
        lost_color in found_color or found_color in lost_color
    ):
        score += 15.0

    lost_brand = (lost_item.get("brand") or "").strip().lower()
    found_brand = (found_item.get("brand") or "").strip().lower()
    if lost_brand and found_brand and (
        lost_brand in found_brand or found_brand in lost_brand
    ):
        score += 15.0

    lost_tags = {t.lower() for t in (lost_item.get("tags") or [])}
    found_tags = {t.lower() for t in (found_item.get("tags") or [])}
    if lost_tags and found_tags:
        union = lost_tags | found_tags
        if union:
            jaccard = len(lost_tags & found_tags) / len(union)
            score += jaccard * 25.0

    lost_loc = (lost_item.get("location") or "").strip().lower()
    found_loc = (found_item.get("location") or "").strip().lower()
    if lost_loc and found_loc and (lost_loc in found_loc or found_loc in lost_loc):
        score += 20.0

    return round(min(100.0, score), 1)


def evaluate_pair(
    lost_item: Dict[str, Any],
    found_item: Dict[str, Any],
    use_ai: bool = True,
) -> Dict[str, Any]:
    """Evaluate a lost/found pair using heuristic + optional Gemini semantic scoring."""
    heuristic = compute_heuristic_score(lost_item, found_item)

    if not use_ai:
        return {
            "score": heuristic,
            "reason": f"Heuristic attribute & location match ({heuristic:.0f}%).",
        }

    ai_result = agents.score_match_with_ai(lost_item, found_item)
    blended = round(0.3 * heuristic + 0.7 * ai_result["score"], 1)
    return {
        "score": blended,
        "reason": ai_result["reason"],
    }


def find_matches_for_item(
    item_id: int,
    min_score: float = 40.0,
    use_ai: bool = True,
) -> List[Dict[str, Any]]:
    """Find and persist candidate matches for a given item ID."""
    target = db.get_item_by_id(item_id)
    if not target:
        return []

    opposite_type = "found" if target["item_type"] == "lost" else "lost"
    candidates = db.get_items(item_type=opposite_type, status="open")

    results: List[Dict[str, Any]] = []
    for candidate in candidates:
        lost_item = target if target["item_type"] == "lost" else candidate
        found_item = candidate if target["item_type"] == "lost" else target

        evaluation = evaluate_pair(lost_item, found_item, use_ai=use_ai)
        if evaluation["score"] >= min_score:
            questions = (
                agents.generate_verification_questions(lost_item, found_item)
                if use_ai
                else []
            )
            match_id = db.upsert_match(
                lost_item_id=lost_item["id"],
                found_item_id=found_item["id"],
                score=evaluation["score"],
                reason=evaluation["reason"],
                verification_questions=questions,
            )
            results.append(
                {
                    "match_id": match_id,
                    "lost_item_id": lost_item["id"],
                    "found_item_id": found_item["id"],
                    "score": evaluation["score"],
                    "reason": evaluation["reason"],
                    "verification_questions": questions,
                }
            )

    results.sort(key=lambda x: x["score"], reverse=True)
    return results
