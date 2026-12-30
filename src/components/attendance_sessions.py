"""Explicit class boundaries for face and voice attendance."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import streamlit as st
from httpx import RequestError
from supabase import PostgrestAPIError as APIError

from src.components.attendance_state import AttendanceSession
from src.database.attendance_db import saved_sessions


RECENT = timedelta(hours=1)


def _label(session_id, timestamp):
    when = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(timezone.utc)
    return f"{when:%Y-%m-%d %H:%M UTC} · {session_id[:8]}"


def _activate(current, session_id=None, logged_at=None):
    if current.session_id != session_id or session_id is None:
        # Replacing the whole object invalidates old dialogs and pending captures.
        st.session_state.attendance_session = AttendanceSession(
            current.teacher_id, current.subject_id, session_id or str(uuid4()), logged_at
        )
    current.choosing = None
    st.rerun()


def choose_session(current):
    new, resume = st.columns(2)
    if new.button("New Session", width="stretch"):
        current.choosing = "new"
    if resume.button("Resume Session", width="stretch"):
        current.choosing = "resume"

    if not current.choosing:
        if current.session_id:
            label = (_label(current.session_id, current.logged_at) if current.logged_at
                     else f"Unsaved · {current.session_id[:8]}")
            st.caption(f"Active class · {label}. Use this session for both face and voice.")
        else:
            st.info("Start a new class or resume a saved session before scanning.")
        return

    if st.button("Cancel", key="cancel_session_choice"):
        current.choosing = None
        st.rerun()
    try:
        sessions = saved_sessions(current.subject_id)
    except (APIError, RequestError):
        st.error("Could not check saved sessions. Check the attendance migration and retry.")
        return
    if current.photos or current.scan:
        st.warning("Switching classes will discard unsaved scans and photos.")

    if current.choosing == "new":
        cutoff = datetime.now(timezone.utc) - RECENT
        recent = {sid: ts for sid, ts in sessions.items()
                  if datetime.fromisoformat(ts.replace("Z", "+00:00")) >= cutoff}
        if not recent and not current.photos and not current.scan:
            _activate(current)
        if recent:
            st.warning("Attendance was saved for this subject in the last hour. "
                       "Resume it unless this is a different class.")
            if None in recent:
                st.caption("Older app records without a session ID cannot be resumed.")
        sessions = recent
    options = [sid for sid in sessions if sid]
    if options:
        selected = st.selectbox("Saved class", options,
                                format_func=lambda sid: _label(sid, sessions[sid]))
        if st.button("Resume selected session", type="primary"):
            _activate(current, selected, sessions[selected])
    elif current.choosing == "resume":
        st.info("No resumable sessions for this subject.")
    if current.choosing == "new" and st.button("Start separate class"):
        _activate(current)
