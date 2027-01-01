"""Download a study result without linking an external account."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import streamlit as st

from src.ai.studio_files import calendar_file, word_file
from src.ai.studio_mcp import TOOLS


@st.dialog("Download study material")
def download_dialog(message):
    studio = st.session_state.get("studio_session")
    if not studio or not any(m is message for m in studio.current.messages):
        st.warning("Reopen the result in your current chat.")
        return
    result = message["study_result"]
    tool = message["mcp"]["tool"]
    key = message["key"]
    name = result.get("guide") or TOOLS[tool]
    filename = "nexusclass-" + name.lower().replace(" ", "-")
    st.subheader(name)
    answers = tool == "quiz" and st.checkbox("Include answer key", key="answers_" + key)
    st.download_button(
        "Download Word document", word_file(tool, result, answers=answers),
        file_name=filename + ("-with-answers" if answers else "") + ".docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        key="word_" + key, icon=":material/download:", on_click="ignore", width="stretch",
    )
    if tool != "plan":
        return
    st.divider()
    st.subheader("Calendar")
    zone = ZoneInfo("Asia/Kolkata")
    first, second = st.columns(2)
    date = first.date_input("First day", datetime.now(zone).date() + timedelta(days=1), key="date_" + key)
    clock = second.time_input("Start time (India)", time(18), key="time_" + key)
    if date is None or clock is None:
        return
    start = datetime.combine(date, clock, tzinfo=zone)
    days = len(result["schedule"])
    sessions = "1 session" if days == 1 else f"{days} daily sessions"
    st.caption(f"{sessions} · {message['mcp']['minutes']} minutes each · No guests")
    st.download_button(
        "Download calendar file", calendar_file(result, start, key),
        file_name=filename + ".ics", mime="text/calendar", key="calendar_" + key,
        icon=":material/calendar_month:", on_click="ignore", width="stretch",
    )
    st.caption("Import the .ics file in your calendar app to add the sessions. Nothing is sent automatically.")
