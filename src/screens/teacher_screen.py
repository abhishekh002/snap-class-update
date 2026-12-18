
import time
import mimetypes
from html import escape
from src.ai.document_reader import extract_document_text
from src.database.notes_db import get_note_download, get_notes_for_teacher, delete_note
from src.database.live_tests_db import (
    get_teacher_live_test_attempts,
    get_teacher_live_tests,
    live_test_deadline,
)
from src.components.dialog_upload_note import upload_note_dialog
from src.components.dialog_blackboard_digitizer import blackboard_digitizer_dialog
from src.components.assessment_flow import render_assessment_tab
from src.components.live_test import (
    LOCAL_TIMEZONE,
    render_live_test_tab,
    render_teacher_live_test_review,
)
from src.components.markdown_utils import sanitize_mermaid_blocks
from src.components.dialog_ai_chat import open_ai_learning_dialog

from datetime import datetime, timezone

import streamlit as st
from supabase import PostgrestAPIError as APIError
from storage3.exceptions import StorageApiError

from src.components.footer import footer_dashboard
from src.components.dialog_create_subject import create_subject_dialog
from src.ui.base_layout import style_base_layout, style_sunset

from src.components.header import LOGO_DATA_URI

from src.database.db import (
    check_teacher_exists,
    check_teacher_email_exists,
    create_teacher,
    delete_teacher_subject,
    get_attendance_for_teacher,
    get_teacher_subject,
    teacher_login,
)
from src.components.password_reset import (
    finish_password_reset,
    request_password_reset,
    reset_resend_wait,
    validate_reset_token,
    verify_password_reset_code,
)
from src.components.email_intelligence import (
    EmailIntelligenceError,
    check_email_reputation,
)

from src.components.subject_card import Subject_card

from src.components.dialog_share_subject import share_subject_dialog
from src.components.dialog_add_photo import add_photos_dialog
from src.components.dialog_attendance_result import attendance_result_dialog
from src.components.dialog_voice import voice_attendance_dialog

from src.pipelines.face_pipeline import predict_attendance

import numpy as np

from src.database.config import supabase

import pandas as pd

from src.database.config import supabase

@st.dialog("Delete Subject")
def confirm_delete_subject(subject_id, subject_name, teacher_id):
    st.warning(
        f"Delete **{subject_name}**? This will also permanently delete its student "
        "enrollments and attendance records."
    )
    cancel_col, delete_col = st.columns(2)
    with cancel_col:
        if st.button("Cancel", width="stretch", key=f"cancel_delete_{subject_id}"):
            st.rerun()
    with delete_col:
        if st.button(
            "Delete Subject",
            type="primary",
            width="stretch",
            key=f"confirm_delete_{subject_id}",
        ):
            try:
                deleted = delete_teacher_subject(subject_id, teacher_id)
            except Exception as error:
                st.error(f"Could not delete the subject: {error}")
                return

            if not deleted:
                st.error("Subject not found or you do not have permission to delete it.")
                return

            st.toast(f"{subject_name} and its related records were deleted.")
            st.rerun()


def register_teacher(
    teacher_username,
    teacher_name,
    teacher_email,
    teacher_pass,
    teacher_pass_confirm,
):
    if not all((teacher_username, teacher_name, teacher_email, teacher_pass, teacher_pass_confirm)):
        return False, "All fields are required."
    email_parts = teacher_email.strip().rsplit("@", 1)
    if len(email_parts) != 2 or not email_parts[0] or "." not in email_parts[1]:
        return False, "Enter a valid email address."
    if teacher_pass != teacher_pass_confirm:
        return False, "Passwords don't match."

    if len(teacher_pass) < 6:
        return False, "Password must be at least 6 characters."

    try:
        if check_teacher_exists(teacher_username):
            return False, "That username is already taken."
        if check_teacher_email_exists(teacher_email):
            return False, "That email address is already in use."
        st.session_state.pop("teacher_registration_warning", None)
        try:
            reputation = check_email_reputation(teacher_email.strip().lower())
        except EmailIntelligenceError as error:
            # Reputation is advisory: keep registration available if a third-party
            # check is unavailable. SignOps OTP remains the inbox ownership check.
            st.session_state["teacher_registration_warning"] = (
                f"Email reputation could not be checked ({error}). "
                "You can continue; you will still need access to this inbox "
                "for verification codes."
            )
        else:
            if reputation.is_format_valid is False or reputation.is_mx_valid is False:
                return False, "That email address or its domain cannot receive email."
            if reputation.is_disposable is True:
                return False, "Please register with an email address you can keep access to."
            if reputation.deliverability_status == "undeliverable":
                return False, "That email address appears unable to receive email."
        create_teacher(teacher_username, teacher_pass, teacher_name, teacher_email)
    except APIError as error:
        if error.code == "42703" and "teachers.email" in error.message:
            return (
                False,
                "Teacher email support is not enabled in the database yet. "
                "In Supabase, open SQL Editor and run the SQL in "
                "supabase/migrations/20261029220000_add_teacher_email.sql, "
                "then try again.",
            )
        return False, f"Could not register the teacher: {error.message}"
    return True, "Account created successfully. Log in now."


def teacher_screen():
    style_base_layout()
    if st.session_state.get("teacher_data") is not None:
        style_sunset("teacher-dashboard")
        teacher_dashboard()
    elif st.session_state.get("teacher_login_type", "login") == "login":
        style_sunset("teacher-reset" if st.query_params.get("reset_token") else "teacher-login")
        teacher_screen_login()
    elif st.session_state.teacher_login_type == "register":
        style_sunset("teacher-register")
        teacher_screen_register()


def teacher_dashboard():
    teacher = st.session_state.teacher_data
    section_titles = {
        "take_attendance": "Take Attendance",
        "manage_subjects": "Manage Subjects",
        "attendance_records": "Attendance Records",
        "live_tests": "Live Tests",
        "course_notes": "Course Notes",
    }
    current_tab = st.session_state.get("current_teacher_tab")
    if current_tab not in section_titles:
        current_tab = "take_attendance"
        st.session_state.current_teacher_tab = current_tab

    st.markdown("""
        <style>
            .st-key-teacher_dashboard_panel {
                box-sizing:border-box;
                width:min(1280px,calc(100% - 2rem));
                margin:1.25rem auto 1rem;
                padding:1.1rem clamp(1rem,3vw,2rem) 1.5rem;
                border:1px solid #ded7c8;
                border-radius:16px;
                background:#fffdf8;
                box-shadow:0 8px 24px rgba(49,61,49,.05);
            }
            .st-key-teacher_dashboard_topbar { width:100%; }
            .st-key-teacher_dashboard_topbar [data-testid="stHorizontalBlock"] { align-items:center; }
            .st-key-teacher_dashboard_topbar img[alt="Nexusclass AI logo"] {
                display:block; width:min(400px,100%); height:auto;
            }
            .st-key-teacher_dashboard_topbar [data-testid="stColumn"]:has(button) {
                display:flex; justify-content:flex-end;
            }
            .teacher-welcome {
                box-sizing:border-box;
                width:100%;
                margin:1rem auto 0;
                padding:1rem 0 0;
                border-top:1px solid rgba(56,88,68,.16);
                text-align:left;
            }
            .teacher-welcome .eyebrow {
                color: #65746a;
                font-size: .72rem;
                font-weight: 700;
                letter-spacing: .14em;
                text-transform: uppercase;
            }
            .teacher-welcome h1 {
                margin: .4rem 0 .35rem !important;
                color: #26382e !important;
                font-size: clamp(1.8rem, 3.6vw, 2.7rem) !important;
                line-height: 1.12 !important;
            }
            .teacher-welcome p {
                margin: 0;
                color: #526457 !important;
                line-height: 1.55;
            }
            .st-key-teacher_dashboard_tabs,
            .st-key-teacher_dashboard_content {
                box-sizing:border-box;
                width:min(1216px,calc(100% - 2rem));
                margin-inline:auto;
            }
            .st-key-teacher_dashboard_tabs .stButton > button {
                min-height:2.9rem;
                border-radius:9px !important;
                font-size:.88rem;
            }
            @media (max-width: 640px) {
                .st-key-teacher_dashboard_panel { margin:.75rem auto 1rem; padding:.75rem 1rem 1.2rem; border-radius:12px; }
                .st-key-teacher_dashboard_topbar img[alt="Nexusclass AI logo"] { width:min(300px,100%); }
                .st-key-teacher_dashboard_topbar [data-testid="stHorizontalBlock"] { gap:.5rem; }
                .teacher-welcome { padding:.8rem 0 0; }
                .st-key-teacher_dashboard_topbar [data-testid="stColumn"]:has(button) .stButton > button { padding-inline:.5rem !important; }
            }
        </style>
    """, unsafe_allow_html=True)
    teacher_name = escape(str(teacher.get("name") or "Teacher"))
    with st.container(key="teacher_dashboard_panel"):
        with st.container(key="teacher_dashboard_topbar"):
            logo_col, action_col = st.columns([3, 2], vertical_alignment="center", gap="large")
            with logo_col:
                st.markdown(f"<img src=\"{LOGO_DATA_URI}\" alt=\"Nexusclass AI logo\" />", unsafe_allow_html=True)
            with action_col:
                btn_ai_col, btn_log_col = st.columns(2, gap="small")
                with btn_ai_col:
                    if st.button("AI Studio", key="teacher_ai_header_btn", icon=":material/auto_awesome:", width="stretch"):
                        open_ai_learning_dialog(audience="teacher")
                with btn_log_col:
                    if st.button("Logout", type="secondary", key="teacher_logout", width="stretch"):
                        del st.session_state["teacher_data"]
                        st.session_state["teacher_login_type"] = "login"
                        st.session_state.pop("current_teacher_tab", None)
                        st.rerun()
        st.markdown(f"""
            <section class="teacher-welcome">
              <span class="eyebrow">Teacher workspace</span>
              <h1>Welcome back, {teacher_name}</h1>
              <p>Take attendance, manage your classes, and keep learning on track.</p>
            </section>
        """, unsafe_allow_html=True)

    st.markdown("""
        <style>
            .st-key-take_attendance button,
            .st-key-manage_subjects button,
            .st-key-attendance_records button,
            .st-key-live_tests button,
            .st-key-course_notes button {
                min-height: 3.15rem;
                padding: .55rem .65rem !important;
            }
            .st-key-take_attendance button p,
            .st-key-manage_subjects button p,
            .st-key-attendance_records button p,
            .st-key-live_tests button p,
            .st-key-course_notes button p {
                width: auto !important;
                max-width: none !important;
                overflow: visible !important;
                text-overflow: clip !important;
                white-space: nowrap !important;
                font-size: .88rem;
            }
            @media (max-width: 760px) {
                .st-key-take_attendance button p,
                .st-key-manage_subjects button p,
                .st-key-attendance_records button p,
                .st-key-live_tests button p,
                .st-key-course_notes button p {
                    white-space: normal !important;
                    line-height: 1.15;
                }
            }
        </style>
    """, unsafe_allow_html=True)

    with st.container(key="teacher_dashboard_tabs"):
        tab1, tab2, tab3, tab4, tab5 = st.columns(5, gap="small")
        with tab1:
            type1 = "primary" if st.session_state.current_teacher_tab == "take_attendance" else 'tertiary'
            if st.button("Take Attendance", width="stretch", type=type1, icon=":material/fact_check:", key="take_attendance"):
                st.session_state.current_teacher_tab = "take_attendance"
                st.rerun()
        with tab2:
            type2 = "primary" if st.session_state.current_teacher_tab == "manage_subjects" else 'tertiary'
            if st.button("Manage Subjects", width="stretch", type=type2, icon=":material/menu_book:", key="manage_subjects"):
                st.session_state.current_teacher_tab = "manage_subjects"
                st.rerun()
        with tab3:
            type3 = "primary" if st.session_state.current_teacher_tab == "attendance_records" else 'tertiary'
            if st.button("Attendance Records", width="stretch", type=type3, icon=":material/assignment:", key="attendance_records"):
                st.session_state.current_teacher_tab = "attendance_records"
                st.rerun()
        with tab4:
            type4 = "primary" if st.session_state.current_teacher_tab == "live_tests" else 'tertiary'
            if st.button("Live Tests", width="stretch", type=type4, icon=":material/timer:", key="live_tests"):
                st.session_state.current_teacher_tab = "live_tests"
                st.rerun()
        with tab5:
            type5 = "primary" if st.session_state.current_teacher_tab == "course_notes" else 'tertiary'
            if st.button("Course Notes", width="stretch", type=type5, icon=":material/folder_shared:", key="course_notes"):
                st.session_state.current_teacher_tab = "course_notes"
                st.rerun()
    with st.container(key="teacher_dashboard_content"):
        st.divider()
        if st.session_state.current_teacher_tab == "take_attendance":
            teacher_tab_take_attendance()
        if st.session_state.current_teacher_tab == "manage_subjects":
            teacher_tab_manage_subjects()
        if st.session_state.current_teacher_tab == "attendance_records":
            teacher_tab_attendance_records()
        if st.session_state.current_teacher_tab == "live_tests":
            teacher_tab_live_tests()
        if st.session_state.current_teacher_tab == "course_notes":
            teacher_tab_course_notes()
    footer_dashboard()


def _teacher_section_header(title, description, eyebrow):
    st.markdown(f"""
        <style>
            .teacher-section-intro {{
                margin: .35rem 0 1.25rem;
                padding: 1.15rem 1.35rem;
                border: 1px solid #ded7c8;
                border-top: 3px solid #a58b58;
                border-radius: 12px;
                background: #fffdf8;
                box-shadow: 0 5px 16px rgba(49,61,49,.045);
            }}
            .teacher-section-intro .eyebrow {{
                color: #8a7650;
                font-size: .7rem;
                font-weight: 700;
                letter-spacing: .13em;
                text-transform: uppercase;
            }}
            .teacher-section-intro h2 {{
                margin: .3rem 0 .35rem !important;
                color: #385844 !important;
                font-size: clamp(1.45rem, 2.8vw, 2rem) !important;
                line-height: 1.2 !important;
            }}
            .teacher-section-intro p {{
                margin: 0;
                color: #65746a !important;
                line-height: 1.55;
            }}
        </style>
        <section class="teacher-section-intro">
          <span class="eyebrow">{escape(str(eyebrow))}</span>
          <h2>{escape(str(title))}</h2>
          <p>{escape(str(description))}</p>
        </section>
    """, unsafe_allow_html=True)


@st.dialog("Assessment", width="large")
def _teacher_note_assessment_dialog(note: dict):
    render_assessment_tab(note)


@st.dialog("Course Live Test", width="large")
def _teacher_note_live_test_dialog(note: dict):
    st.markdown("#### Set up a live test for this course note")
    st.markdown(
        "1. Enter a title and topics. You can create questions yourself or generate a draft from the course note.\n"
        "2. Choose the start date, India time, duration, and question count.\n"
        "3. Add MCQ and Theory questions, edit and reorder them, set their marks, then publish.\n\n"
        "Published tests appear in the student dashboard under **Live Tests**, "
        "between **Assessments** and **Learning Hub**."
    )
    source_key = f"live_test_source_text_{note['id']}"
    if source_key not in st.session_state:
        note_text = note.get("description") or ""
        try:
            download = get_note_download(note)
        except (APIError, PermissionError, RuntimeError, StorageApiError, OSError) as error:
            st.warning(f"Could not read the attached course file; generation will use the note summary and topics. {error}")
        else:
            if download:
                file_bytes, file_name = download
                try:
                    attachment_text = extract_document_text(file_name, file_bytes)
                except ValueError as error:
                    if not note_text:
                        st.warning(f"The attachment could not provide readable text: {error}")
                else:
                    note_text = f"{note_text}\n\n{attachment_text}".strip()
        st.session_state[source_key] = note_text
    else:
        note_text = st.session_state[source_key]
    render_live_test_tab(note, note_text)


@st.dialog("Create standalone test from external material", width="large")
def _teacher_external_live_test_dialog(teacher_id):
    subjects = get_teacher_subject(teacher_id)
    if not subjects:
        st.warning("Create a course before scheduling a standalone test.")
        return
    subject_options = {
        f"{subject['name']} ({subject['subject_code']})": subject
        for subject in subjects
    }
    selected_subject = st.selectbox(
        "Course for this test",
        list(subject_options),
        key="standalone_live_test_subject",
    )
    subject = subject_options[selected_subject]
    st.info(
        "The uploaded source stays private to teachers. Students receive only the published test questions. "
        "This test appears in Live Tests, not under a course chapter or note."
    )
    external_note = {
        "id": f"external_{subject['subject_id']}",
        "subject_id": subject["subject_id"],
        "subject_name": subject["name"],
        "teacher_id": teacher_id,
        "title": "External source material",
        "_standalone_external": True,
    }
    render_live_test_tab(external_note, "")


def teacher_tab_course_notes():
    teacher_id = st.session_state.teacher_data.get("teacher_id", st.session_state.teacher_data.get("id"))
    _teacher_section_header(
        "Course Notes & Materials",
        "Upload notes and study guides for your classes. Enrolled students can access them here.",
        "Learning resources",
    )
    st.markdown("""
        <style>
            .st-key-btn_upload_note_modal button,
            .st-key-btn_bb_digitize button,
            .st-key-btn_teacher_notes_ai button {
                min-height: 3.35rem;
                white-space: normal;
                line-height: 1.25;
            }
        </style>
    """, unsafe_allow_html=True)

    col_up, col_bb, col_ai = st.columns([1, 1, 1])
    with col_up:
        if st.button("Upload Course Notes", type="primary", icon=":material/upload_file:", key="btn_upload_note_modal", width="stretch"):
            upload_note_dialog()
        st.caption("Share PDFs, slides, and study guides with your class.")
    with col_bb:
        if st.button("Blackboard-to-Notes Auto-Digitizer", icon=":material/photo_camera:", key="btn_bb_digitize", width="stretch", help="Turn a classroom board photo into structured notes."):
            blackboard_digitizer_dialog()
        st.caption("Turn board photos into shareable notes.")
    with col_ai:
        if st.button("Lesson & Discussion Studio", icon=":material/auto_awesome:", key="btn_teacher_notes_ai", width="stretch"):
            open_ai_learning_dialog(audience="teacher")
        st.caption("Plan lessons, class discussions, and quick quizzes.")

    st.divider()
    try:
        notes = get_notes_for_teacher(teacher_id)
    except (APIError, PermissionError, RuntimeError) as error:
        st.error(f"Could not load course notes: {error}")
        return
    if not notes:
        st.info("You haven't uploaded any notes yet. Use Upload Course Notes or Blackboard-to-Notes Auto-Digitizer above to get started.")
        return

    st.info(
        "To schedule a test, find its course note below and choose **Live Test**. "
        "Review the AI-generated questions before publishing; students will find "
        "published tests in their Live Tests dashboard."
    )

    subjects_map = {}
    for n in notes:
        s_name = n.get("subject_name", "General")
        subjects_map.setdefault(s_name, []).append(n)

    for subj_name, subj_notes in subjects_map.items():
        st.subheader(f"📖 {subj_name}")
        for note in subj_notes:
            with st.container(border=True):
                c_info, c_action = st.columns([3, 1])
                with c_info:
                    st.markdown(f"**{note['title']}**")
                    if note.get("description"):
                        st.markdown(sanitize_mermaid_blocks(note["description"]))
                    st.caption(f"Uploaded: {note.get('created_at', '')} | Size: {note.get('file_size_kb', 0)} KB")
                with c_action:
                    if st.button("Assessment", key=f"assessment_teacher_{note['id']}", width="stretch", icon=":material/assignment:"):
                        _teacher_note_assessment_dialog(note)
                    if st.button("Live Test", key=f"live_test_teacher_{note['id']}", width="stretch", icon=":material/timer:"):
                        _teacher_note_live_test_dialog(note)
                    try:
                        download = get_note_download(note)
                    except (APIError, RuntimeError, StorageApiError) as error:
                        st.error(f"Could not download this note: {error}")
                        download = None
                    if download:
                        file_bytes, file_name = download
                        st.download_button(
                            label="⬇️ Download Original File",
                            data=file_bytes,
                            file_name=file_name,
                            mime=(
                                mimetypes.guess_type(file_name)[0]
                                or "application/octet-stream"
                            ),
                            key=f"dl_teacher_{note['id']}",
                            width="stretch",
                            on_click="ignore",
                        )
                    if st.button("🗑️ Delete", key=f"del_note_{note['id']}", width="stretch"):
                        try:
                            deleted = delete_note(note["id"], teacher_id)
                        except (
                            APIError,
                            PermissionError,
                            RuntimeError,
                            StorageApiError,
                            ValueError,
                            OSError,
                        ) as error:
                            st.error(f"Could not complete note deletion: {error}")
                        else:
                            if deleted:
                                st.toast(
                                    "Note and attachment deleted. Linked assessments, "
                                    "submissions, and grades were preserved."
                                )
                                st.rerun()
                            else:
                                st.error("This note could not be found or is not yours to delete.")


def teacher_tab_live_tests():
    teacher_id = st.session_state.teacher_data.get(
        "teacher_id", st.session_state.teacher_data.get("id")
    )
    _teacher_section_header(
        "Course Live Tests",
        "Create tests from course notes or private external uploads, then grade and publish results.",
        "Teacher tools",
    )
    st.info(
        "Choose a course note to begin, or create a standalone test from the + upload option. "
        "External source files stay private to the teacher; students only receive the reviewed test."
    )
    st.caption(
        "MCQ questions are marked automatically. Gemini suggests marks and feedback for written answers; "
        "review submissions and approve marks before publishing results to students."
    )
    if st.button(
        "+ Upload material and create standalone test",
        type="primary",
        icon=":material/add:",
        key="teacher_standalone_upload_test",
    ):
        _teacher_external_live_test_dialog(teacher_id)
    try:
        subjects = get_teacher_subject(teacher_id)
    except Exception as error:
        subjects = []
        st.error(f"Could not load your courses: {error}")

    try:
        notes = get_notes_for_teacher(teacher_id)
    except (APIError, PermissionError, RuntimeError) as error:
        st.error(f"Could not load course notes for live tests: {error}")
        return
    if not notes:
        st.info("No course notes yet. Use the + button above to create a standalone test from a private upload.")

    for subject in subjects:
        try:
            standalone_tests = get_teacher_live_tests(
                None, subject_id=subject["subject_id"]
            )
        except (APIError, PermissionError, RuntimeError) as error:
            st.error(f"Could not load standalone tests for {subject['name']}: {error}")
            continue
        if not standalone_tests:
            continue
        st.markdown(f"#### {escape(str(subject['name']))} · External source tests")
        for test in standalone_tests:
            start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
            start_local = start.astimezone(LOCAL_TIMEZONE)
            duration_minutes = int(test["duration_minutes"])
            deadline_local = live_test_deadline(test).astimezone(LOCAL_TIMEZONE)
            with st.expander(
                f"{test['title']} · {start_local.strftime('%d %b %Y, %I:%M %p')} India time"
            ):
                st.write(f"Topics: {', '.join(test.get('topics') or [])}")
                st.caption(
                    f"Standalone test · Duration {duration_minutes / 60:g} hour(s) · "
                    f"Deadline {deadline_local.strftime('%A, %d %b %Y at %I:%M %p')} India time"
                )
                try:
                    attempts = get_teacher_live_test_attempts(str(test["id"]))
                except (APIError, PermissionError, RuntimeError) as error:
                    st.error(f"Could not load student marks: {error}")
                    continue
                if attempts:
                    st.dataframe(
                        [
                            {
                                "Student": row.get("student_name", "Student"),
                                "Status": row.get("status"),
                                "Mark": f"{row['score']}%" if row.get("score") is not None else row.get("grading_status", "Pending teacher review").replace("_", " ").title(),
                                "Submitted": row.get("submitted_at"),
                            }
                            for row in attempts
                        ],
                        hide_index=True,
                        width="stretch",
                    )
                else:
                    st.caption("No students have started this test yet.")
                render_teacher_live_test_review(
                    test, attempts, key_prefix=f"teacher_standalone_test_{test['id']}"
                )

    notes_by_subject = {}
    for note in notes:
        notes_by_subject.setdefault(note.get("subject_name", "General"), []).append(note)
    for subject_name, subject_notes in notes_by_subject.items():
        st.markdown(f"#### {escape(str(subject_name))}")
        for note in subject_notes:
            with st.container(border=True):
                note_column, action_column = st.columns([4, 1], vertical_alignment="center")
                with note_column:
                    st.markdown(f"**{escape(str(note.get('title') or 'Untitled course note'))}**")
                    if note.get("description"):
                        st.caption(note["description"])
                    st.caption(
                        f"Uploaded: {note.get('created_at', '')} · "
                        f"{note.get('file_size_kb', 0)} KB"
                    )
                with action_column:
                    if st.button(
                        "Schedule / Manage",
                        key=f"teacher_live_test_dashboard_{note['id']}",
                        icon=":material/timer:",
                        width="stretch",
                    ):
                        _teacher_note_live_test_dialog(note)

                try:
                    tests = get_teacher_live_tests(str(note["id"]))
                except (APIError, PermissionError, RuntimeError) as error:
                    st.error(f"Could not load test results for this note: {error}")
                    continue

                for test in tests:
                    start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
                    start_local = start.astimezone(LOCAL_TIMEZONE)
                    duration_minutes = int(test["duration_minutes"])
                    deadline_local = live_test_deadline(test).astimezone(LOCAL_TIMEZONE)
                    with st.expander(
                        f"{test['title']} · {start_local.strftime('%d %b %Y, %I:%M %p')} India time"
                    ):
                        st.write(f"Topics: {', '.join(test.get('topics') or [])}")
                        st.caption(
                            f"Duration: {duration_minutes / 60:g} hour(s) · "
                            f"Deadline: {deadline_local.strftime('%A, %d %b %Y at %I:%M %p')} India time"
                        )
                        try:
                            attempts = get_teacher_live_test_attempts(str(test["id"]))
                        except (APIError, PermissionError, RuntimeError) as error:
                            st.error(f"Could not load student marks: {error}")
                            continue
                        submitted = [row for row in attempts if row.get("status") == "submitted"]
                        if submitted:
                            st.success(
                                f"{len(submitted)} submitted test"
                                f"{'s' if len(submitted) != 1 else ''} · marks saved"
                            )
                            st.dataframe(
                                [
                                    {
                                        "Student": row.get("student_name", "Student"),
                                        "Status": row.get("status"),
                                        "Mark": f"{row['score']}%" if row.get("score") is not None else row.get("grading_status", "Pending teacher review").replace("_", " ").title(),
                                        "Submitted": row.get("submitted_at"),
                                    }
                                    for row in attempts
                                ],
                                hide_index=True,
                                width="stretch",
                            )
                        elif attempts:
                            st.info("Students have started, but no tests have been submitted yet.")
                            st.dataframe(
                                [
                                    {
                                        "Student": row.get("student_name", "Student"),
                                        "Status": row.get("status"),
                                        "Mark": "—",
                                        "Submitted": row.get("submitted_at"),
                                    }
                                    for row in attempts
                                ],
                                hide_index=True,
                                width="stretch",
                            )
                        else:
                            st.caption("No students have started this live test yet.")
                        render_teacher_live_test_review(
                            test, attempts, key_prefix=f"teacher_dashboard_test_{test['id']}"
                        )


def teacher_tab_take_attendance():
    teacher_id = st.session_state.teacher_data['teacher_id']
    _teacher_section_header(
        "Take Attendance with AI",
        "Choose a class, add classroom photos, and review the AI attendance results.",
        "Smart attendance",
    )

    if 'attendance_images' not in st.session_state:
        st.session_state.attendance_images = []

    subjects = get_teacher_subject(teacher_id)
    if not subjects:
        st.warning("You haven't created any subjects yet. Create one to get started.")
        return

    subject_options = {f"{s['name']} - {s['subject_code']}": s['subject_id'] for s in subjects}

    col1, col2 = st.columns([3, 1],vertical_alignment='bottom')

    with col1:
        selected_subject_label = st.selectbox('Select Subject', options=list(subject_options.keys()))

    with col2:
        if st.button(
            "Add Photos",
            type="primary",
            icon=":material/add_a_photo:",
            width="stretch",
        ):
            add_photos_dialog()
    selected_subject_id = subject_options[selected_subject_label]

    st.divider()
    if 'attendance_images' in st.session_state and st.session_state.attendance_images:
        st.header('Added Photos')
        gallery_cols = st.columns(4)

        for idx, img in enumerate(st.session_state.attendance_images):
            with gallery_cols[idx % 4]:
                st.image(img, width='stretch', caption=f'Photo {idx+1}')
    has_photos = bool(st.session_state.attendance_images)
    if len(st.session_state.attendance_images) > 1:
        st.info(
            f"📐 **Panoramic Multi-Shot Roll Call Active** ({len(st.session_state.attendance_images)} room angles staged). "
            "The AI pipeline will scan all room angles and automatically deduplicate students who appear in overlapping edge sections."
        )

    c1, c2, c3 = st.columns(3)

    with c1:
        if st.button(
            "Clear all photos",
            width="stretch",
            type="tertiary",
            icon=":material/delete:",
            disabled=not has_photos,
        ):
            st.session_state.attendance_images = []
            st.rerun()

    with c2:

        if st.button(
            "Run Face Analysis",
            width="stretch",
            type="secondary",
            icon=":material/analytics:",
            disabled=not has_photos,
        ):
            try:
                enrolled_res = (
                    supabase.table("subject_students")
                    .select("*, students(*)")
                    .eq("subject_id", selected_subject_id)
                    .execute()
                )
            except APIError as error:
                st.error(f"Could not load enrolled students: {error.message}")
                return

            enrolled_students = enrolled_res.data or []
            if not enrolled_students:
                st.warning("No students are enrolled in this subject.")
                return

            candidate_student_ids = [
                node["students"]["student_id"]
                for node in enrolled_students
                if node.get("students")
                and node["students"].get("student_id") is not None
            ]
            if not candidate_student_ids:
                st.warning("No valid student enrollment records were found.")
                return

            with st.spinner("Deep scanning classroom photos..."):
                detected_sources = {}
                photo_analysis = []
                student_names = {
                    str(node["students"]["student_id"]): node["students"]["name"]
                    for node in enrolled_students
                    if node.get("students")
                    and node["students"].get("student_id") is not None
                }

                for image_index, image in enumerate(
                    st.session_state.attendance_images,
                    start=1,
                ):
                    image_array = np.array(image.convert("RGB"))
                    detected, _, face_count = predict_attendance(
                        image_array,
                        candidate_student_ids=candidate_student_ids,
                    )
                    for student_id in detected:
                        detected_sources.setdefault(str(student_id), []).append(
                            f"Photo {image_index}"
                        )
                    recognized_names = [
                        student_names[str(student_id)]
                        for student_id in detected
                        if str(student_id) in student_names
                    ]
                    if recognized_names:
                        photo_analysis.append(
                            f"Photo {image_index}: recognized "
                            f"{', '.join(recognized_names)}."
                        )
                    elif face_count:
                        photo_analysis.append(
                            f"Photo {image_index}: detected {face_count} face(s), "
                            "but none confidently matched an enrolled student. "
                            "Try a closer, clearer photo with good lighting."
                        )
                    else:
                        photo_analysis.append(
                            f"Photo {image_index}: no faces detected. "
                            "Try a closer photo with good lighting."
                        )

                dedup_count = sum(1 for s in detected_sources.values() if len(s) > 1)
                if dedup_count > 0:
                    photo_analysis.insert(
                        0,
                        f"📐 Panoramic Deduplication: Automatically identified and deduplicated {dedup_count} student(s) appearing across overlapping camera angles."
                    )

                results, attendance_to_log = [], []
                logged_at = datetime.now(timezone.utc).isoformat()

                for node in enrolled_students:
                    student = node.get("students")
                    if not student:
                        continue

                    sources = detected_sources.get(str(student["student_id"]), [])
                    is_present = bool(sources)
                    results.append({
                        "Name": student["name"],
                        "ID": student["student_id"],
                        "Sources": ", ".join(sources) if is_present else "-",
                        "Status": "✅ Present" if is_present else "❌ Absent",
                    })
                    attendance_to_log.append({
                        "student_id": student["student_id"],
                        "subject_id": selected_subject_id,
                        "logged_at": logged_at,
                        "is_present": is_present,
                    })

                if not attendance_to_log:
                    st.warning("No valid student enrollment records were found.")
                    return

            attendance_result_dialog(
                pd.DataFrame(results),
                attendance_to_log,
                photo_analysis=photo_analysis,
            )
    with c3:
        if st.button(
            "Use Voice Attendance",
            type="primary",
            width="stretch",
            icon=":material/mic:",
        ):
            voice_attendance_dialog(selected_subject_id)



def teacher_tab_manage_subjects():
    teacher_id = st.session_state.teacher_data["teacher_id"]
    _teacher_section_header(
        "Manage Subjects",
        "Organize your classes, share enrollment codes, and track class activity.",
        "Class setup",
    )
    _, create_col = st.columns([3, 1])
    with create_col:
        if st.button('Create New Subject', width='stretch'):
            create_subject_dialog(teacher_id)

    subjects = get_teacher_subject(teacher_id)
    if subjects:
        for sub in subjects:
            stats = [
                ("👥", "Students", sub["total_students"]),
                ("⏰", "Attendance Records", sub["total_attendance_records"]),
            ]

            def subject_actions(
                subject_name=sub["name"],
                subject_code=sub["subject_code"],
                subject_id=sub["subject_id"],
            ):
                share_col, delete_col = st.columns(2)
                with share_col:
                    if st.button(
                        "Share subject code",
                        key=f"share_{subject_code}",
                        icon=":material/share:",
                        width="stretch",
                    ):
                        share_subject_dialog(subject_name, subject_code)
                with delete_col:
                    if st.button(
                        "Delete",
                        key=f"delete_{subject_id}",
                        icon=":material/delete:",
                        type="secondary",
                        width="stretch",
                    ):
                        confirm_delete_subject(subject_id, subject_name, teacher_id)

            Subject_card(
                name=sub["name"],
                code=sub["subject_code"],
                section=sub["section"],
                stats=stats,
                footer_callback=subject_actions,
            )
    else:
        st.info("No subjects found. Create one above.")
def teacher_tab_attendance_records():
    _teacher_section_header(
        "Attendance Records",
        "Review attendance by class and session, including present and absent counts.",
        "Class insights",
    )

    teacher_id = st.session_state.teacher_data["teacher_id"]
    try:
        records = get_attendance_for_teacher(teacher_id)
    except APIError as error:
        st.error(f"Could not load attendance records: {error.message}")
        return

    if not records:
        st.info("No attendance records yet.")
        return

    rows = []
    for record in records:
        subject = record.get("subjects")
        if not isinstance(subject, dict):
            continue

        logged_at = record.get("logged_at")
        try:
            logged_time = datetime.fromisoformat(
                logged_at.replace("Z", "+00:00")
            ) if logged_at else None
        except (TypeError, ValueError):
            logged_time = None

        rows.append(
            {
                "ts_group": logged_time.isoformat() if logged_time else str(logged_at or "N/A"),
                "Time": (
                    logged_time.strftime("%Y-%m-%d %I:%M %p")
                    if logged_time
                    else "N/A"
                ),
                "Subject": subject.get("name", "Unknown"),
                "Subject Code": subject.get("subject_code", "N/A"),
                "Student": (
                    record.get("students", {}).get("name", "Student")
                    if isinstance(record.get("students"), dict)
                    else "Student"
                ),
                "Registration Number": (
                    record.get("students", {}).get("registration_number") or "N/A"
                    if isinstance(record.get("students"), dict)
                    else "N/A"
                ),
                "is_present": bool(record.get("is_present", False)),
            }
        )

    if not rows:
        st.info("No displayable attendance records were found.")
        return

    records_df = pd.DataFrame(rows)
    summary = (
        records_df.groupby(
            ["ts_group", "Time", "Subject", "Subject Code"],
            dropna=False,
        )
        .agg(
            Present_Count=("is_present", "sum"),
            Total_Count=("is_present", "count"),
        )
        .reset_index()
    )
    session_options = {}
    for index, session in summary.reset_index(drop=True).iterrows():
        label = (
            f"{session['Time']} - {session['Subject']} | "
            f"{session['Subject Code']} | Session {index + 1}"
        )
        session_options[label] = (session["ts_group"], session["Subject Code"])

    with st.container(border=True):
        st.markdown("#### View student attendance")
        st.caption("Choose a session to see each student's attendance result.")
        selected_session_label = st.selectbox(
            "Attendance session",
            list(session_options),
            key=f"attendance_detail_picker_{teacher_id}",
        )
        show_detail = st.button(
            "Show attendance",
            icon=":material/visibility:",
            type="secondary",
            width="stretch",
            key=f"show_attendance_detail_{teacher_id}",
        )
        detail_state_key = f"selected_attendance_detail_{teacher_id}"
        if show_detail:
            st.session_state[detail_state_key] = selected_session_label

    if st.session_state.get(detail_state_key) == selected_session_label:
        session_time, session_code = session_options[selected_session_label]
        detail_rows = records_df[
            (records_df["ts_group"] == session_time)
            & (records_df["Subject Code"] == session_code)
        ]
        st.markdown("""
            <style>
                .attendance-detail-heading {
                    margin: 1.35rem 0 .9rem;
                    padding: 1.15rem 1.35rem;
                    border: 1px solid #ded7c8;
                    border-top: 3px solid #a58b58;
                    border-radius: 12px;
                    background: #fffdf8;
                    box-shadow: 0 5px 16px rgba(49,61,49,.045);
                }
                .attendance-detail-heading span {
                    color: #8a7650;
                    font-size: .7rem;
                    font-weight: 700;
                    letter-spacing: .13em;
                    text-transform: uppercase;
                }
                .attendance-detail-heading h3 {
                    margin: .3rem 0 0;
                    color: #26382e;
                    font-size: 1.25rem;
                    line-height: 1.35;
                }
            </style>
        """, unsafe_allow_html=True)
        st.markdown(
            f'<section class="attendance-detail-heading">'
            f'<span>Session roster</span>'
            f'<h3>{escape(selected_session_label.rsplit(" | Session ", 1)[0])}</h3>'
            f'</section>',
            unsafe_allow_html=True,
        )
        present_count = int(detail_rows["is_present"].sum())
        total_count = len(detail_rows)
        present_metric, absent_metric, total_metric = st.columns(3)
        present_metric.metric("Present", present_count)
        absent_metric.metric("Absent", total_count - present_count)
        total_metric.metric("Students", total_count)

        detail_table = detail_rows[
            ["Student", "Registration Number", "is_present"]
        ].rename(
            columns={"is_present": "Present"}
        )
        detail_table["Present"] = detail_table["Present"].map(
            {True: "Present", False: "Absent"}
        )
        styled_detail_table = (
            detail_table.style
            .set_table_styles(
                [
                    {
                        "selector": "table",
                        "props": [
                            ("border-collapse", "separate"),
                            ("border-spacing", "0"),
                            ("border", "1px solid #dce1d6"),
                            ("border-radius", "14px"),
                            ("overflow", "hidden"),
                        ],
                    },
                    {
                        "selector": "thead th",
                        "props": [
                            ("background-color", "#e6ece1"),
                            ("color", "#385844"),
                            ("font-weight", "700"),
                            ("padding", ".8rem 1rem"),
                            ("border-bottom", "1px solid #dce1d6"),
                        ],
                    },
                    {
                        "selector": "tbody td",
                        "props": [
                            ("color", "#26382e"),
                            ("padding", ".8rem 1rem"),
                            ("border-bottom", "1px solid #e8ebe4"),
                        ],
                    },
                    {
                        "selector": "tbody tr:nth-child(even) td",
                        "props": [("background-color", "#f8f7f1")],
                    },
                ]
            )
            .map(
                lambda value: (
                    "background-color: #e2eadc; color: #385844; font-weight: 700;"
                    if value == "Present"
                    else "background-color: #efe3d7; color: #744b40; font-weight: 700;"
                ),
                subset=["Present"],
            )
        )
        st.dataframe(styled_detail_table, hide_index=True, width="stretch")



def teacher_password_reset():
    reset_token = st.query_params.get("reset_token")
    if not reset_token:
        return False
    if isinstance(reset_token, list):
        reset_token = reset_token[0]
    reset_token = str(reset_token).strip()

    c_hdr1, c_hdr2 = st.columns([3, 1], vertical_alignment="center")
    with c_hdr1:
        st.header("Reset Your Teacher Password")
    with c_hdr2:
        if st.button("Back to Login", type="secondary", key="cancel_reset_top"):
            if "reset_token" in st.query_params:
                del st.query_params["reset_token"]
            st.rerun()

    teacher = validate_reset_token(reset_token)
    if teacher is None:
        st.error("This password reset link is invalid or has expired.")
        if st.button("Return to login", key="invalid_reset_return"):
            if "reset_token" in st.query_params:
                del st.query_params["reset_token"]
            st.rerun()
        return True

    teacher_display = teacher.get("name") or teacher.get("username") or teacher.get("email")
    st.info(f"Setting new password for: **{teacher_display}** (`{teacher.get('email')}`)")

    password = st.text_input(
        "New password",
        type="password",
        placeholder="Enter at least 6 characters",
        key="teacher_reset_password",
    )
    confirm_password = st.text_input(
        "Confirm new password",
        type="password",
        placeholder="Re-enter new password",
        key="teacher_reset_password_confirm",
    )

    btn_col1, btn_col2 = st.columns([2, 1])
    with btn_col1:
        if st.button("Update password", type="primary", key="update_teacher_password", width="stretch"):
            if len(password) < 6:
                st.warning("Password must be at least 6 characters.")
            elif password != confirm_password:
                st.warning("Passwords don't match.")
            else:
                if not finish_password_reset(teacher, password):
                    st.error("Password could not be updated. Please request a new reset link.")
                else:
                    if "reset_token" in st.query_params:
                        del st.query_params["reset_token"]
                    st.session_state["teacher_login_type"] = "login"
                    st.session_state["teacher_password_reset_success"] = "Password updated successfully! You can now sign in with your new password."
                    st.rerun()
    with btn_col2:
        if st.button("Cancel", type="secondary", key="cancel_reset_bottom", width="stretch"):
            if "reset_token" in st.query_params:
                del st.query_params["reset_token"]
            st.rerun()
    return True



def _teacher_auth_styles():
    st.markdown("""
        <style>
            /* Streamlit keeps the previous widget mounted during email delivery. */
            [data-testid="stDialog"]:has(.st-key-sending_teacher_reset_code) .st-key-send_teacher_reset_code {
                display:none !important;
            }
            .st-key-teacher_auth_panel {
                box-sizing:border-box;
                width:min(1280px,calc(100% - 2rem));
                margin:1.25rem auto 1.4rem;
                padding:1rem clamp(1rem,3vw,2rem) 1.6rem;
                border:1px solid #ded7c8;
                border-radius:16px;
                background:#fffdf8;
                box-shadow:0 8px 24px rgba(49,61,49,.05);
            }
            .st-key-teacher_auth_header {
                box-sizing:border-box;
                width:100%;
                margin:0 auto .25rem;
            }
            .st-key-teacher_auth_header [data-testid="stHorizontalBlock"] { align-items:center; }
            .st-key-teacher_auth_header img[alt="Nexusclass AI"] { width:min(400px,100%) !important; }
            .st-key-teacher_auth_header [data-testid="stColumn"]:has(button) {
                display:flex; justify-content:flex-end;
            }
            .st-key-teacher_auth_actions {
                box-sizing:border-box;
                width:min(1136px,calc(100% - 2rem));
                margin:1.2rem auto 0;
            }
            .st-key-teacher_auth_actions [data-testid="stHorizontalBlock"] { align-items:stretch; gap:.8rem; }
            .st-key-teacher_auth_fields {
                box-sizing:border-box;
                width:min(760px,calc(100% - 2rem));
                margin:.8rem auto 0;
                padding:1.25rem 1.4rem;
                border:1px solid #ded7c8;
                border-radius:12px;
                background:#fffefa;
                box-shadow:0 5px 16px rgba(49,61,49,.04);
            }
            .st-key-teacher_auth_fields [data-testid="stTextInput"] { max-width:none; }
            .st-key-teacher_auth_fields .st-key-teacher_auth_actions {
                width:100%; margin:1rem auto 0;
            }
            .st-key-teacher_auth_fields .st-key-teacher_auth_actions [data-testid="stColumn"] { min-width:0 !important; }
            .teacher-auth-hero {
                box-sizing:border-box;
                width:100%;
                margin:0 auto;
                padding:1rem 0 .5rem;
                text-align: left;
            }
            .teacher-auth-hero .eyebrow {
                color: #8a7650;
                font-size: .72rem;
                font-weight: 700;
                letter-spacing: .14em;
                text-transform: uppercase;
            }
            .teacher-auth-hero h1 {
                margin: .4rem 0 .35rem !important;
                color: #26382e !important;
                font-size: clamp(1.8rem, 3.5vw, 2.5rem) !important;
                line-height: 1.12 !important;
            }
            .teacher-auth-hero p {
                margin: 0;
                color: #526457 !important;
                line-height: 1.55;
            }
            .stApp div[data-testid="stTextInput"] {
                box-sizing:border-box;
                width:100%;
                max-width:1136px;
                margin-inline: auto;
            }
            .stApp [data-testid="stWidgetLabel"] p { color:#26382e !important; }
            .stApp input {
                min-height:2.85rem;
                padding-inline:.9rem !important;
                border-color:#ded7c8 !important;
                border-radius:8px !important;
                background:#fffefa !important;
            }
            .stApp div[data-testid="stExpander"] {
                max-width: 760px;
                margin-inline: auto;
                border-color: #dce1d6;
                border-radius: 14px;
                background: rgba(255,254,250,.6);
            }
            @media (max-width: 640px) {
                .st-key-teacher_auth_panel { margin:.75rem auto 1rem; padding:.75rem 1rem 1.2rem; border-radius:12px; }
                .st-key-teacher_auth_fields { width:100%; padding:1rem; }
                .st-key-teacher_auth_header { margin:0 auto; }
                .st-key-teacher_auth_header img[alt="Nexusclass AI"] { width:min(300px,100%) !important; }
                .st-key-teacher_auth_header [data-testid="stHorizontalBlock"] { gap:.5rem; }
                .teacher-auth-hero { padding:.8rem 0 .3rem; }
                .st-key-teacher_auth_fields [data-testid="stHorizontalBlock"] { flex-wrap:wrap; }
                .st-key-teacher_auth_fields [data-testid="stColumn"] { min-width:100% !important; }
                .st-key-teacher_auth_actions [data-testid="stHorizontalBlock"] { flex-wrap:wrap; gap:.55rem; }
                .st-key-teacher_auth_actions [data-testid="stColumn"] { min-width:100% !important; }
            }
        </style>
    """, unsafe_allow_html=True)


def _teacher_auth_hero(title, description):
    st.markdown(f"""
        <section class="teacher-auth-hero">
          <span class="eyebrow">Nexusclass AI · Teacher workspace</span>
          <h1>{escape(str(title))}</h1>
          <p>{escape(str(description))}</p>
        </section>
    """, unsafe_allow_html=True)



# Tick locally so typing in the verification fields is uninterrupted. The only
# event sent to Streamlit asks the dialog to recheck the server deadline.
_reset_countdown = st.components.v2.component(
    "teacher_reset_countdown",
    html='<button type="button" disabled>Resend code in <span role="timer"></span></button>',
    css="""
        button {
            min-height: 2.65rem; padding: .55rem 1.15rem; border-radius: 9px;
            border: 1px solid #bcc6be; background: #f1f3ef; color: #44574c;
            font: 600 .94rem "DM Sans", "Segoe UI", sans-serif; cursor: not-allowed;
        }
        span { display: inline-block; font-variant-numeric: tabular-nums; }
    """,
    js="""
        export default function({parentElement, data, setTriggerValue}) {
            const label = parentElement.querySelector('[role="timer"]');
            const end = performance.now() + data.remainingMs;
            let timeout;
            function tick() {
                const ms = end - performance.now();
                if (ms <= 0) {
                    label.textContent = '00:00';
                    setTriggerValue('elapsed', true);
                    return;
                }
                const seconds = Math.ceil(ms / 1000);
                label.textContent = seconds === 60 ? '01:00' : '00:' + String(seconds).padStart(2, '0');
                timeout = setTimeout(tick, ms - (seconds - 1) * 1000);
            }
            tick();
            return () => clearTimeout(timeout);
        }
    """,
)


@st.dialog("Forgot password?", width="medium")
def _teacher_forgot_password_dialog():
    pending_otp = st.session_state.get("password_reset_otp")
    if pending_otp and pending_otp.get("code"):
        st.session_state.pop("password_reset_otp", None)
        st.session_state.pop("password_reset_code", None)
        pending_otp = None
    if pending_otp and "teacher_reset_email" not in st.session_state:
        st.session_state["teacher_reset_email"] = pending_otp["email"]
    reset_email = st.text_input(
        "Teacher account email",
        placeholder="teacher@example.com",
        key="teacher_reset_email",
    )
    reset_email_normalized = reset_email.strip().lower()
    if pending_otp and pending_otp["email"] != reset_email_normalized:
        st.session_state.pop("password_reset_otp", None)
        st.session_state.pop("password_reset_code", None)
        pending_otp = None
        st.warning("The email address changed. Request a new reset code.")

    send_area = st.empty()
    remaining = reset_resend_wait(reset_email_normalized)
    # Read the click before rendering the action so delivery, cooldown and
    # retry all occupy the same place and there is never a second send button.
    if not remaining and st.session_state.get("send_teacher_reset_code"):
        if not reset_email_normalized:
            st.warning("Enter the email address used for your teacher account.")
        else:
            send_area.button("Sending reset code…", key="sending_teacher_reset_code", disabled=True)
            try:
                success, status = request_password_reset(reset_email_normalized)
            except Exception:
                st.error("Could not send the reset code. Try again shortly or contact the administrator.")
            else:
                remaining = reset_resend_wait(reset_email_normalized)
                if not success and status != "cooldown":
                    st.info("If this email belongs to a teacher account, check its inbox for a reset code.")

    if remaining:
        with send_area.container():
            _reset_countdown(
                key="teacher_reset_countdown",
                data={"remainingMs": remaining * 1000},
                on_elapsed_change=lambda: None,
            )
    else:
        send_label = "Resend code" if pending_otp else "Send password reset code"
        send_area.button(send_label, key="send_teacher_reset_code")

    pending_otp = st.session_state.get("password_reset_otp")
    if pending_otp:
        st.info("Enter the latest code from your email. It expires in 10 minutes.")
        st.text_input(
            "6-digit verification code",
            max_chars=6,
            placeholder="Enter 6-digit code",
            key="password_reset_code",
        )
        new_password = st.text_input(
            "New password",
            type="password",
            key="password_reset_new_password",
        )
        confirm_password = st.text_input(
            "Confirm new password",
            type="password",
            key="password_reset_confirm_password",
        )

        if st.button("Verify code and reset password", type="primary", key="verify_password_reset"):
            code_input = st.session_state.get("password_reset_code", "").strip()
            if time.time() >= pending_otp["expires_at"]:
                st.session_state.pop("password_reset_otp", None)
                st.session_state.pop("password_reset_code", None)
                st.error("That code has expired. Request a new reset code.")
            elif pending_otp["attempts"] >= 5:
                st.session_state.pop("password_reset_otp", None)
                st.session_state.pop("password_reset_code", None)
                st.error("Too many incorrect attempts. Request a new reset code.")
            elif len(code_input) != 6 or not code_input.isdigit():
                st.warning("Enter the 6-digit code from your email.")
            elif len(new_password) < 6:
                st.warning("Password must be at least 6 characters.")
            elif new_password != confirm_password:
                st.warning("Passwords don't match.")
            else:
                try:
                    if not verify_password_reset_code(pending_otp, code_input):
                        pending_otp["attempts"] += 1
                        if pending_otp["attempts"] >= 5:
                            st.session_state.pop("password_reset_otp", None)
                            st.session_state.pop("password_reset_code", None)
                            st.error("Too many incorrect attempts. Request a new reset code.")
                        else:
                            st.error("Incorrect verification code.")
                        return
                    updated = finish_password_reset(pending_otp, new_password)
                except Exception:
                    st.error("Could not update the password. Try again shortly.")
                    return
                if not updated:
                    st.error("Password could not be updated. Request a new reset code.")
                    return
                st.session_state.pop("password_reset_code", None)
                st.session_state.pop("password_reset_new_password", None)
                st.session_state.pop("password_reset_confirm_password", None)
                st.session_state["teacher_password_reset_success"] = (
                    "Password updated successfully! You can now sign in with your new password."
                )
                st.rerun()

def teacher_screen_login():
    if "teacher_registration_message" in st.session_state:
        st.success(st.session_state.pop("teacher_registration_message"))
    if "teacher_registration_warning" in st.session_state:
        st.warning(st.session_state.pop("teacher_registration_warning"))
    if "teacher_password_reset_success" in st.session_state:
        st.success(st.session_state.pop("teacher_password_reset_success"))
    if st.query_params.get("reset_token"):
        with st.container(key="teacher_reset_panel"):
            teacher_password_reset()
        footer_dashboard()
        return

    _teacher_auth_styles()
    with st.container(key="teacher_auth_panel"):
        with st.container(key="teacher_auth_header"):
            c1, c2 = st.columns([3, 1], vertical_alignment="center", gap="large")
            with c1:
                st.markdown(f"""
                    <div style="display:flex;align-items:center;justify-content:flex-start;
                        min-height:74px;width:100%;">
                      <img src="{LOGO_DATA_URI}" alt="Nexusclass AI"
                        style="display:block;width:min(400px,100%);height:auto;margin:0;" />
                    </div>
                """, unsafe_allow_html=True)
            with c2:
                if st.button("Back to Home", type="secondary", key="loginbackbtn"):
                    st.session_state["login_type"] = None
                    st.session_state["teacher_login_type"] = "login"
                    st.session_state.pop("current_teacher_tab", None)
                    st.rerun()

        _teacher_auth_hero(
            "Welcome, teacher",
            "Sign in to manage attendance, subjects, and classroom learning.",
        )
    with st.container(key="teacher_auth_fields"):
        teacher_email = st.text_input(
            "Enter your email address",
            placeholder="teacher@example.com",
            key="teacher_login_email",
        )
        teacher_pass = st.text_input("Enter your password", type="password", placeholder="Enter your password", key="teacher_login_password")
        with st.container(key="teacher_auth_actions"):
            btnc1, btnc2, btnc3 = st.columns(3, gap="medium")
            with btnc1:
                if st.button("Login", type="primary", icon=":material/passkey:", width="stretch"):
                    teacher = teacher_login(teacher_email, teacher_pass)
                    if teacher:
                        st.session_state.teacher_data = teacher
                        st.rerun()
                    st.error("Invalid email or password.")
            with btnc2:
                if st.button("Register instead", type="secondary", icon=":material/person_add:", width="stretch"):
                    st.session_state.teacher_login_type = "register"
                    st.rerun()
            with btnc3:
                if st.button(
                    "Forgot password?",
                    key="open_teacher_password_reset",
                    icon=":material/lock_reset:",
                    type="tertiary",
                    width="stretch",
                ):
                    _teacher_forgot_password_dialog()

    footer_dashboard()

def teacher_screen_register():
    _teacher_auth_styles()
    with st.container(key="teacher_auth_panel"):
        with st.container(key="teacher_auth_header"):
            c1, c2 = st.columns([3, 1], vertical_alignment="center", gap="large")
            with c1:
                st.markdown(f"""
                    <div style="display:flex;align-items:center;justify-content:flex-start;
                        min-height:74px;width:100%;">
                      <img src="{LOGO_DATA_URI}" alt="Nexusclass AI"
                        style="display:block;width:min(400px,100%);height:auto;margin:0;" />
                    </div>
                """, unsafe_allow_html=True)
            with c2:
                if st.button("Back to Home", type="secondary", key="register_back_home"):
                    st.session_state["login_type"] = None
                    st.session_state["teacher_login_type"] = "login"
                    st.session_state.pop("current_teacher_tab", None)
                    st.rerun()

        _teacher_auth_hero(
            "Create your teacher account",
            "Set up your workspace to take attendance and manage your classes.",
        )

    with st.container(key="teacher_auth_fields"):
        username_col, name_col = st.columns(2, gap="medium")
        with username_col:
            teacher_username = st.text_input("Enter a username", placeholder="@abhishekh", key="teacher_register_username")
        with name_col:
            teacher_name = st.text_input("Enter your name", placeholder="Abhishekh Kumar Tiwari", key="teacher_register_name")
        teacher_email = st.text_input(
            "Enter your email address",
            placeholder="teacher@example.com",
            key="teacher_register_email",
        )
        password_col, confirm_col = st.columns(2, gap="medium")
        with password_col:
            teacher_pass = st.text_input("Enter your password", type="password", placeholder="Enter your password", key="teacher_register_password")
        with confirm_col:
            teacher_pass_confirm = st.text_input("Confirm your password", type="password", placeholder="Confirm your password", key="teacher_register_password_confirm")

        with st.container(key="teacher_auth_actions"):
            btnc1, btnc2 = st.columns(2, gap="medium")
            with btnc1:
                if st.button("Register now", type="primary", icon=":material/passkey:", width="stretch"):
                    success, message = register_teacher(
                        teacher_username,
                        teacher_name,
                        teacher_email,
                        teacher_pass,
                        teacher_pass_confirm,
                    )
                    if success:
                        st.session_state.teacher_registration_message = message
                        st.session_state.teacher_login_type = "login"
                        st.rerun()
                    else:
                        st.error(message)

            with btnc2:
                if st.button("Log in instead", type="secondary", icon=":material/passkey:", width="stretch"):
                    st.session_state.teacher_login_type = "login"
                    st.rerun()

    footer_dashboard()

  


    
