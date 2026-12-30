import streamlit as st
from supabase import PostgrestAPIError as APIError

from src.components.dialog_attendance_result import review_attendance
from src.database.config import supabase
from src.pipelines.voice_pipeline import process_bulk_audio
from src.ui import show_html


@st.dialog("Voice Attendance", width="large")
def voice_attendance_dialog(session, scan):
    if not session.is_current(st.session_state, scan):
        st.warning("The class or login changed. Start a new recording.")
        return
    if not scan.rows:
        recording = st.empty()
        with recording.container():
            rows = _record_voice_attendance(session.subject_id, scan.key)
        if not rows:
            return
        scan.rows = rows
        recording.empty()

    review_attendance(session, scan)


def _record_voice_attendance(subject_id, scan_key):
    show_html("dialogs/voice_recording.html")
    audio_data = st.audio_input("Record classroom audio", key=f"voice_audio_{scan_key}")
    if audio_data:
        st.success("Recording ready to analyze.")
    else:
        st.caption("Your recording stays in this attendance flow until you analyze or close the dialog.")

    if not st.button("Analyze voice attendance", width="stretch", type="primary",
                     key=f"analyze_voice_audio_{scan_key}"):
        return
    if audio_data is None:
        st.warning("Record classroom audio before analyzing.")
        return

    try:
        enrolled_response = (
            supabase.table("subject_students")
            .select("student_id, students(student_id, name, voice_embedding)")
            .eq("subject_id", subject_id)
            .execute()
        )
    except APIError as error:
        st.error(f"Could not load enrolled students: {error.message}")
        return

    enrolled_students = [
        node["students"]
        for node in enrolled_response.data or []
        if isinstance(node.get("students"), dict) and node["students"].get("student_id") is not None
    ]
    if not enrolled_students:
        st.warning("No students are enrolled in this subject.")
        return

    candidates = {
        str(student["student_id"]): student["voice_embedding"]
        for student in enrolled_students
        if student.get("voice_embedding") is not None
    }
    if not candidates:
        st.error("No enrolled students have registered voice profiles.")
        return

    try:
        with st.spinner("Processing audio..."):
            detected_scores = process_bulk_audio(audio_data.getvalue(), candidates)
    except (RuntimeError, ValueError) as error:
        st.error(str(error))
        return
    if detected_scores.keys().isdisjoint(candidates):
        st.warning("No enrolled voices matched. Record again with each student speaking separately.")
        return

    results = []
    for student in enrolled_students:
        student_id = str(student["student_id"])
        score = detected_scores.get(student_id) if student_id in candidates else None
        unmatched = "No match" if student_id in candidates else "No profile"
        results.append({
            "Name": student["name"],
            "ID": student["student_id"],
            "Voice Match": f"{score:.2f}" if score is not None else unmatched,
            "Status": "Present" if score is not None else "Needs review",
        })
    return results
