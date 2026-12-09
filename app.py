import json
import os
from typing import Any, Dict, Optional, Tuple

import streamlit as st

import agents
import db
import matching
import notifications
import orchestrator
import security
import verification
import visibility

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png"}

st.set_page_config(page_title="Lost & Found Detective", page_icon="🕵️")
db.init_db()

st.title("🕵️ Lost & Found Detective")
st.sidebar.title("Navigation")
page = st.sidebar.radio(
    "Choose an action",
    ["Report Lost", "Report Found", "Matches", "Verify Claims", "Handover"],
)

st.sidebar.divider()
st.sidebar.subheader("🔑 Access Token")
viewer_token = st.sidebar.text_input(
    "Your access token",
    type="password",
    help="Enter the token you received when you reported an item to see your own reports.",
)
st.sidebar.caption(
    "Enter the token you received when you reported an item to see your own reports."
)

st.sidebar.divider()
st.sidebar.subheader("🔔 Notifications")
current_user = st.sidebar.text_input("Your name", placeholder="e.g., Alex Morgan")
if current_user.strip() and viewer_token.strip():
    user_name = current_user.strip()
    unread = db.get_unread_count(user_name)
    st.sidebar.write(f"Unread notifications: **{unread}**")
    user_notifs = db.get_notifications(user_name)
    for n in user_notifs:
        if not n["read"]:
            st.sidebar.info(n["message"])
            if st.sidebar.button("Mark as read", key=f"read_{n['id']}"):
                db.mark_read(n["id"])
                st.rerun()
        else:
            st.sidebar.caption(f"✓ {n['message']}")
elif current_user.strip():
    st.sidebar.caption("Enter your access token above to view notifications.")


def _process_photo(
    uploaded_file: Any, caption: str, public_desc: str = ""
) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """Validate, tag, and display an uploaded photo if present and non-sensitive."""
    ok, err_msg, image_bytes, mime_type, safe_name = security.validate_upload(
        uploaded_file
    )
    if not ok:
        db.log_audit("blocked_upload", safe_name, err_msg)
        st.error(err_msg)
        return False, None

    if image_bytes is None:
        return True, None

    with st.spinner("Analyzing photo with Detective AI..."):
        tags = agents.tag_item(image_bytes, mime_type)

    if security.is_sensitive(tags or {}, public_desc):
        st.info("Sensitive item: please contact the security desk")
    else:
        st.image(image_bytes, caption=caption, use_container_width=True)

    if tags is None:
        st.warning("Could not read the photo. Try a clearer image.")
    else:
        st.json(tags)

    return True, tags


def render_report_lost() -> None:
    """Render the Report Lost item form and handle submission."""
    st.subheader("Report Lost Item")
    with st.form("report_lost_form", clear_on_submit=True):
        owner = st.text_input("Your Name *", placeholder="e.g., Alex Morgan")
        photo = st.file_uploader(
            "Optional Photo (JPG or PNG, max 5 MB)",
            type=["jpg", "jpeg", "png"],
        )
        description = st.text_area(
            "Item Description *",
            placeholder="Describe color, brand, size, or any distinguishing features...",
        )
        location = st.text_input(
            "Last Seen Location *",
            placeholder="e.g., Main Library, 2nd Floor",
        )
        lost_at = st.text_input(
            "Lost Date / Time",
            placeholder="e.g., 2026-12-09 10:30 AM",
        )
        submitted = st.form_submit_button("Submit Lost Report", type="primary")

    if not submitted:
        return

    if security.has_html_tags(owner) or security.has_html_tags(location):
        db.log_audit("rejected_input", "lost", "HTML tags detected in name or location.")
        st.error("Name and location cannot contain HTML tags (< or >).")
        return

    owner_clean = security.clean_text(owner, 100)
    desc_clean = security.clean_text(description, 1000)
    loc_clean = security.clean_text(location, 200)
    lost_at_clean = security.clean_text(lost_at, 100)

    if not owner_clean or not desc_clean or not loc_clean:
        st.error("Please fill in all required fields: Your Name, Item Description, and Last Seen Location.")
        return

    ok, tags = _process_photo(
        photo, caption=f"Lost item reported by {owner_clean}", public_desc=desc_clean
    )
    if not ok:
        return

    token, token_hash = visibility.generate_owner_token()
    report_id = db.save_lost(
        owner=owner_clean,
        public_desc=desc_clean,
        attributes=tags or {},
        location=loc_clean,
        lost_at=lost_at_clean,
        owner_hash=token_hash,
    )
    if security.is_sensitive(tags or {}, desc_clean):
        try:
            notifications.set_status("lost", report_id, "SECURITY_DESK")
            db.log_audit("sensitive_item", f"lost:{report_id}", "Routed to SECURITY_DESK.")
        except ValueError as exc:
            db.log_audit("sensitive_item", f"lost:{report_id}", f"Kept status: {exc}")
        st.warning("Sensitive item: please contact the security desk")
    res = orchestrator.handle_event("lost_saved", {"item_id": report_id})
    matches = res.get("matches", [])
    st.success(f"Lost item report saved! Your Report ID is **#{report_id}**.")
    st.info("Save this access token (shown once) to view your report and matches:")
    st.code(token)
    if matches:
        st.info(f"Found {len(matches)} potential match(es). Check the **Matches** page!")


def render_report_found() -> None:
    """Render the Report Found item form and handle submission."""
    st.subheader("Report Found Item")
    with st.form("report_found_form", clear_on_submit=True):
        finder = st.text_input("Finder Name *", placeholder="e.g., Jordan Lee")
        photo = st.file_uploader(
            "Optional Photo (JPG or PNG, max 5 MB)",
            type=["jpg", "jpeg", "png"],
        )
        public_desc = st.text_area(
            "Public Description",
            placeholder="General description visible to potential owners (avoid giving away secret details)...",
        )
        secret_details = st.text_area(
            "Secret Details *",
            help="Hidden details only the true owner would know. Never shown publicly",
            placeholder="e.g., Name on inner tag, specific scratch, wallpaper, or contents...",
        )
        location = st.text_input(
            "Found Location",
            placeholder="e.g., Student Union Cafeteria",
        )
        found_at = st.text_input(
            "Found Date / Time",
            placeholder="e.g., 2026-12-09 11:15 AM",
        )
        where_now = st.text_input(
            "Where It Is Now",
            placeholder="e.g., With campus security desk",
        )
        submitted = st.form_submit_button("Submit Found Report", type="primary")

    if not submitted:
        return

    if security.has_html_tags(finder) or security.has_html_tags(location):
        db.log_audit("rejected_input", "found", "HTML tags detected in finder name or location.")
        st.error("Finder name and location cannot contain HTML tags (< or >).")
        return

    finder_clean = security.clean_text(finder, 100)
    public_desc_clean = security.clean_text(public_desc, 1000)
    secret_clean = security.clean_text(secret_details, 1000)
    loc_clean = security.clean_text(location, 200)
    found_at_clean = security.clean_text(found_at, 100)
    where_now_clean = security.clean_text(where_now, 200)

    if not finder_clean or not secret_clean:
        st.error("Please fill in all required fields: Finder Name and Secret Details.")
        return

    ok, tags = _process_photo(
        photo, caption=f"Found item reported by {finder_clean}", public_desc=public_desc_clean
    )
    if not ok:
        return

    attributes: Dict[str, Any] = dict(tags) if tags else {}
    if where_now_clean:
        attributes["where_it_is_now"] = where_now_clean

    token, token_hash = visibility.generate_owner_token()
    report_id = db.save_found(
        finder=finder_clean,
        public_desc=public_desc_clean,
        secret_details=secret_clean,
        attributes=attributes,
        location=loc_clean,
        found_at=found_at_clean,
        owner_hash=token_hash,
    )
    if security.is_sensitive(attributes, public_desc_clean):
        try:
            notifications.set_status("found", report_id, "SECURITY_DESK")
            db.log_audit("sensitive_item", f"found:{report_id}", "Routed to SECURITY_DESK.")
        except ValueError as exc:
            db.log_audit("sensitive_item", f"found:{report_id}", f"Kept status: {exc}")
        st.warning("Sensitive item: please contact the security desk")
    res = orchestrator.handle_event("found_saved", {"item_id": report_id})
    matches = res.get("matches", [])
    st.success(f"Found item report saved! Your Report ID is **#{report_id}**.")
    st.info("Save this access token (shown once) to manage your found item:")
    st.code(token)
    if matches:
        st.info(f"Found {len(matches)} potential match(es). Check the **Matches** page!")


def render_matches() -> None:
    """Render the Matches page showing suggested matches with scores and reasons."""
    st.subheader("Potential Matches")
    st.write(
        "These pairs of lost and found reports were matched automatically based on "
        "item attributes, description, location, and timing."
    )

    matches = db.get_all_matches()
    visible_matches = []
    for m in matches:
        lost_item = db.get_item("lost", m["lost_id"])
        if lost_item and visibility.can_see_match(viewer_token, lost_item):
            visible_matches.append(m)

    if not visible_matches:
        st.info("No matches visible. Enter your access token in the sidebar to see matches for your lost reports.")
        return

    h1, h2, h3, h4, h5 = st.columns([1, 1, 2, 1.5, 4])
    h1.markdown("**Lost ID**")
    h2.markdown("**Found ID**")
    h3.markdown("**Score**")
    h4.markdown("**Label**")
    h5.markdown("**Reasons**")

    for m in visible_matches:
        score = int(round(m["score"]))
        label = matching.match_label(score)
        try:
            reasons_list = json.loads(m.get("reasons") or "[]")
        except json.JSONDecodeError:
            reasons_list = []
        reasons_text = ", ".join(reasons_list) if reasons_list else "No details"

        c1, c2, c3, c4, c5 = st.columns([1, 1, 2, 1.5, 4])
        c1.write(f"#{m['lost_id']}")
        c2.write(f"#{m['found_id']}")
        with c3:
            st.progress(score / 100.0, text=f"{score}%")
        c4.write(label)
        c5.write(reasons_text)


def render_verify_claims() -> None:
    """Render the Verify Claims page for single or competing claimants."""
    st.subheader("Verify Claims")
    st.write(
        "Select a matched found item, generate verification questions from its hidden "
        "details, and let each claimant submit their answers independently."
    )

    found_items = [
        f
        for f in db.get_open_found()
        if f["status"] in ("MATCHED", "MULTIPLE_CLAIMANTS")
    ]
    if not found_items:
        st.info("No found items are currently ready for verification.")
        return

    options = {
        f["id"]: f"Found #{f['id']}: {f['public_desc'][:60]} ({f['location']})"
        for f in found_items
    }
    selected_found_id = st.selectbox(
        "Step 1: Choose a found item",
        options=list(options.keys()),
        format_func=lambda fid: options[fid],
    )
    found_item = db.get_item("found", selected_found_id)
    if not found_item:
        return

    safe_found = visibility.sanitize_item_for_viewer(viewer_token, found_item)
    st.write(f"**Public Description:** {safe_found['public_desc'] or 'N/A'}")
    st.write(f"**Location:** {safe_found['location'] or 'N/A'}")

    if visibility.can_see_owner(viewer_token, found_item):
        if st.button("Withdraw found item"):
            orchestrator.handle_event("finder_withdrew", {"found_id": selected_found_id})
            st.warning("Found item withdrawn and open claims cancelled.")
            st.rerun()

    matches = db.get_matches_for_found(selected_found_id)
    if not matches:
        st.info("No matching lost claimants found for this item yet.")
        return

    existing_claims = db.get_claims_for_found(selected_found_id)
    claims_by_lost = {c["lost_id"]: c for c in existing_claims}

    if visibility.can_see_claimants(viewer_token, found_item):
        st.markdown("### Step 2: Matching Lost Claimants")
        for m in matches:
            lost_item = db.get_item("lost", m["lost_id"])
            if lost_item:
                label = (
                    lost_item["owner"]
                    if visibility.can_see_owner(viewer_token, lost_item)
                    else f"Lost #{lost_item['id']}"
                )
                st.write(
                    f"- {label} (Match score: {int(round(m['score']))}%)"
                )

    if st.button("Start verification", type="primary"):
        questions = agents.generate_questions(found_item["secret_details"])
        for m in matches:
            lid = m["lost_id"]
            if lid not in claims_by_lost:
                cid = db.save_claim(selected_found_id, lid)
                db.update_claim(cid, None, "PENDING", [], questions)
            else:
                c = claims_by_lost[lid]
                existing_q = json.loads(c.get("questions") or "[]")
                if not existing_q:
                    db.update_claim(c["id"], c["score"], c["status"], json.loads(c.get("answers") or "[]"), questions)
        st.success("Verification questions generated and saved for all claimants.")
        st.rerun()

    claims = db.get_claims_for_found(selected_found_id)
    if not claims:
        return

    st.markdown("### Step 3: Claimant Verification Forms")
    for c in claims:
        lost_item = db.get_item("lost", c["lost_id"])
        if not lost_item or not visibility.can_see_owner(viewer_token, lost_item):
            continue
        claimant_name = lost_item["owner"]
        questions = json.loads(c.get("questions") or "[]")
        if not questions:
            continue

        st.markdown(f"#### Claimant: {claimant_name}")
        if c["status"] == "VERIFIED":
            st.success(f"Status: VERIFIED (Score: {c['score']}%)")
            continue
        elif c["status"] == "ESCALATED":
            st.warning(f"Status: ESCALATED for admin review (Score: {c['score']}%)")
            continue
        elif c["status"] == "REJECTED":
            st.error(f"Status: REJECTED (Score: {c['score']}%)")
            continue

        if c["score"] is not None:
            st.info(f"Answers submitted (Score: {c['score']}%). Waiting for other claimants.")
            continue

        with st.form(f"claim_form_{c['id']}"):
            ans1 = st.text_input(f"Question 1: {questions[0]}", key=f"q1_{c['id']}")
            ans2 = st.text_input(f"Question 2: {questions[1]}", key=f"q2_{c['id']}")
            ans3 = st.text_input(f"Question 3: {questions[2]}", key=f"q3_{c['id']}")
            submitted = st.form_submit_button("Submit answers")

        if submitted:
            answers = [ans1.strip(), ans2.strip(), ans3.strip()]
            with st.spinner("Scoring answers..."):
                ev = orchestrator.handle_event(
                    "claim_submitted",
                    {
                        "claim_id": c["id"],
                        "found_id": selected_found_id,
                        "answers": answers,
                        "secret_details": found_item["secret_details"],
                    },
                )
            if ev.get("status") == "NEEDS_REVIEW":
                st.error(f"Verification needs review: {ev.get('error')}")
                return
            result = ev.get("result", {})
            if result.get("suspicious"):
                st.warning("Suspicious phrasing detected in answers; flagged.")
            outcome = result.get("outcome", "PENDING")
            if outcome == "VERIFIED":
                st.success("Claimant VERIFIED!")
            elif outcome == "ESCALATED":
                st.warning("Claims ESCALATED for admin review due to close scores.")
            elif outcome == "BLOCKED":
                st.error(result.get("reason", "Submission blocked."))
            elif outcome == "REJECTED":
                st.error("Claim(s) REJECTED.")
            else:
                st.info("Answers recorded. Waiting for remaining claimants.")
            st.rerun()


def render_handover() -> None:
    """Render the Handover page for issuing and redeeming one-time handover codes."""
    st.subheader("Item Handover")
    st.write(
        "Verified owners can generate a one-time handover code, and staff can "
        "enter the code below to complete the return."
    )

    verified_items = db.get_verified_found()
    if not verified_items:
        st.info("No verified found items are ready for handover.")
        return

    options = {
        f["id"]: f"Found #{f['id']}: {f['public_desc'] or 'No public description'}"
        for f in verified_items
    }
    selected_found_id = st.selectbox(
        "Select a verified found item",
        options=list(options.keys()),
        format_func=lambda fid: options[fid],
    )

    if st.button("Generate handover code", type="primary"):
        code = notifications.issue_handover_code(selected_found_id)
        if code is None:
            st.warning("A handover code has already been issued or this item is not eligible.")
        else:
            st.code(code)

    with st.form("staff_handover_form"):
        st.markdown("**Staff: enter handover code**")
        code_input = st.text_input("Handover Code", placeholder="e.g., A1B2C3")
        redeemed = st.form_submit_button("Complete Handover")

    if redeemed:
        if notifications.redeem_handover_code(selected_found_id, code_input):
            st.success("Handover complete! Item marked as RETURNED.")
        else:
            st.error("Invalid, missing, or already-used handover code.")


if page == "Report Lost":
    render_report_lost()
elif page == "Report Found":
    render_report_found()
elif page == "Matches":
    render_matches()
elif page == "Verify Claims":
    render_verify_claims()
else:
    render_handover()
