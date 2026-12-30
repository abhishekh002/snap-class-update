from datetime import datetime, timezone

import streamlit as st
from supabase import PostgrestAPIError as APIError

from src.database.db import create_attendance
from src.ui import show_html


@st.dialog("Attendance Review", width="large")
def attendance_result_dialog(session, scan, photo_analysis):
    review_attendance(session, scan, photo_analysis=photo_analysis)


def review_attendance(session, scan, *, photo_analysis=None):
    """Both dialogs keep the original matches separate from the teacher's edits."""
    if not session.is_current(st.session_state, scan):
        st.warning("The class or login changed. Start a new scan.")
        return
    if not any(row["Status"] == "Present" for row in scan.rows):
        st.warning("No enrolled students matched. Please scan again.")
        return

    # Keep the original roll-call time through edits and retries.
    if scan.logged_at is None:
        scan.logged_at = datetime.now(timezone.utc).isoformat()

    is_face = photo_analysis is not None
    show_html("dialogs/attendance_review.html" if is_face else "dialogs/voice_review.html")
    if photo_analysis:
        with st.expander("Face analysis by photo"):
            for detail in photo_analysis:
                st.write(detail)

    st.caption("Edit any Status. Choose Present or Absent for every student marked Needs review.")
    edited = st.data_editor(
        scan.rows,
        key=f"attendance_review_{scan.key}",
        hide_index=True,
        width="stretch",
        num_rows="fixed",
        disabled=[column for column in scan.rows[0] if column != "Status"],
        column_config={
            "Status": st.column_config.SelectboxColumn(
                "Status", options=["Needs review", "Present", "Absent"], required=True
            )
        },
    )
    if [row.get("ID") for row in edited] != [row["ID"] for row in scan.rows]:
        st.error("The review no longer matches the roster. Please scan again.")
        return

    statuses = [row.get("Status") for row in edited]
    present = statuses.count("Present")
    absent = statuses.count("Absent")
    remaining = len(statuses) - present - absent
    counts = st.columns(3)
    counts[0].metric("Present", present)
    counts[1].metric("Absent", absent)
    counts[2].metric("Needs review", remaining)

    discard, save = st.columns(2)
    if discard.button("Discard", key=f"discard_{scan.key}", width="stretch"):
        session.scan = None
        st.rerun()
    if not save.button("Confirm & Save", key=f"save_{scan.key}", width="stretch",
                       type="primary", disabled=remaining > 0):
        return
    if remaining or not session.is_current(st.session_state, scan):
        st.warning("Please review the current class before saving.")
        return

    # Only the status is editable. IDs and subject always come from the original scan.
    logs = [
        {
            "student_id": row["ID"],
            "subject_id": session.subject_id,
            "logged_at": scan.logged_at,
            "is_present": status == "Present",
        }
        for row, status in zip(scan.rows, statuses)
    ]
    try:
        saved_rows = create_attendance(logs)
    except APIError as error:
        st.error(f"Could not save attendance: {error.message}")
        return
    except ValueError as error:
        st.error(str(error))
        return
    if not saved_rows:
        st.error("Supabase did not confirm that attendance records were saved.")
        return

    session.scan = None
    if is_face:
        session.photos.clear()
    st.toast(f"Saved attendance for {len(saved_rows)} student(s).")
    st.rerun()
