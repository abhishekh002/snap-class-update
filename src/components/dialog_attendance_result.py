import streamlit as st
from supabase import PostgrestAPIError as APIError

from src.database.db import create_attendance
from src.ui import show_html


@st.dialog("Attendance Review", width="large")
def attendance_result_dialog(df, logs, photo_analysis=None):
    show_html("dialogs/attendance_review.html")

    present_count = sum(bool(entry.get("is_present")) for entry in logs)
    absent_count = max(0, len(logs) - present_count)
    total_count = len(logs)
    metric_cols = st.columns(3)
    with metric_cols[0]:
        st.metric("Present", present_count)
    with metric_cols[1]:
        st.metric("Absent", absent_count)
    with metric_cols[2]:
        st.metric("Students reviewed", total_count)

    if photo_analysis:
        with st.expander("Face analysis by photo"):
            for analysis in photo_analysis:
                st.write(analysis)
    with st.container(border=True):
        st.dataframe(df, hide_index=True, width="stretch")

    col1, col2 = st.columns(2)

    with col1:
        if st.button("Discard", width="stretch"):
            st.rerun()

    with col2:
        if st.button("Confirm & Save", width="stretch", type="primary"):
            try:
                saved_rows = create_attendance(logs)
                if not saved_rows:
                    st.error("Supabase did not confirm that attendance records were saved.")
                    return

                st.session_state.attendance_images = []
                st.toast(f"Saved attendance for {len(saved_rows)} student(s).")
                st.rerun()
            except APIError as error:
                st.error(f"Could not save attendance: {error.message}")
            except ValueError as error:
                st.error(str(error))
