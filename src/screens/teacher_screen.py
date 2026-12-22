
import time
import mimetypes
from html import escape
from src.ai.document_reader import extract_document_text
from src.database.notes_db import get_note_download, get_notes_for_teacher, delete_note
from src.database.live_tests_db import get_teacher_live_tests
from src.components.dialog_upload_note import upload_note_dialog
from src.components.dialog_blackboard_digitizer import blackboard_digitizer_dialog
from src.components.assessment_flow import render_assessment_tab
from src.components.live_test import (
    render_live_test_tab,
    render_teacher_test_panel,
)
from src.components.markdown_utils import sanitize_mermaid_blocks
from src.components.dialog_ai_chat import open_ai_learning_dialog
from src.components.dialog_telegram import clear_telegram_link, telegram_alerts_dialog

from datetime import datetime, timezone

import streamlit as st
from supabase import PostgrestAPIError as APIError
from storage3.exceptions import StorageApiError

from src.components.footer import render_footer
from src.components.dialog_create_subject import create_subject_dialog
from src.ui import midnight, portal_bar, read_asset, render_html, show_html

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
    if st.session_state.get("teacher_data") is not None:
        midnight("teacher-dashboard")
        teacher_dashboard()
    else:
        register = st.session_state.get("teacher_login_type") == "register" and not st.query_params.get("reset_token")
        midnight("teacher-register" if register else "teacher-login")
        if register:
            teacher_screen_register()
        else:
            teacher_screen_login()


def teacher_dashboard():
    teacher = st.session_state.teacher_data
    section_titles = {
        "take_attendance": "Take Attendance",
        "manage_subjects": "Manage Subjects",
        "attendance_records": "Attendance Records",
        "live_tests": "Live Tests",
        "course_notes": "Course Notes",
    }
    if st.session_state.get("home_exam_role") == "teacher":
        st.session_state.pop("home_exam_role")
        st.session_state.current_teacher_tab = "live_tests"
    current_tab = st.session_state.get("current_teacher_tab")
    if current_tab not in section_titles:
        current_tab = "take_attendance"
        st.session_state.current_teacher_tab = current_tab

    teacher_name = teacher.get("name") or "Teacher"
    with st.container(key="nx_dashboard"):
        with st.container(key="nx_rail"):
            show_html("teacher/welcome.html", teacher_name=teacher_name)
            with st.container(key="nx_navigation"):
                for tab, title in section_titles.items():
                    st.button(
                        title, key=tab, width="stretch",
                        type="primary" if current_tab == tab else "tertiary",
                        on_click=st.session_state.update, kwargs={"current_teacher_tab": tab},
                    )
                if st.button("Telegram Alerts", key="teacher_telegram", type="tertiary", width="stretch"):
                    telegram_alerts_dialog()
            with st.container(key="nx_rail_actions"):
                if st.button("AI Studio", key="teacher_ai_header_btn", type="primary", width="stretch"):
                    open_ai_learning_dialog(audience="teacher")
                if st.button("Logout", key="teacher_logout", width="stretch"):
                    clear_telegram_link()
                    for key in ("teacher_data", "current_teacher_tab", "attendance_images"):
                        st.session_state.pop(key, None)
                    st.session_state.teacher_login_type = "login"
                    st.rerun()

        with st.container(key="nx_content"):
            if current_tab == "live_tests":
                with st.container(key="teacher_exam_schedule"):
                    teacher_tab_live_tests()
            else:
                {
                    "take_attendance": teacher_tab_take_attendance,
                    "manage_subjects": teacher_tab_manage_subjects,
                    "attendance_records": teacher_tab_attendance_records,
                    "course_notes": teacher_tab_course_notes,
                }[current_tab]()
    render_footer()


def _teacher_section_header(title, description, eyebrow):
    show_html("teacher/section_header.html", eyebrow=eyebrow, title=title, description=description)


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

    col_up, col_bb, col_ai = st.columns([1, 1, 1])
    with col_up:
        if st.button("Upload Course Notes", type="primary", icon=":material/upload_file:", key="btn_upload_note_modal", width="stretch"):
            upload_note_dialog()
        st.caption("Share PDFs, slides, and study guides with your class.")
    with col_bb:
        if st.button("Digitize Board", icon=":material/photo_camera:", key="btn_bb_digitize", width="stretch", help="Turn a classroom board photo into structured notes."):
            blackboard_digitizer_dialog()
        st.caption("Turn board photos into shareable notes.")
    with col_ai:
        if st.button("Lesson Studio", icon=":material/auto_awesome:", key="btn_teacher_notes_ai", width="stretch"):
            open_ai_learning_dialog(audience="teacher")
        st.caption("Plan lessons, class discussions, and quick quizzes.")

    st.divider()
    try:
        notes = get_notes_for_teacher(teacher_id)
    except (APIError, PermissionError, RuntimeError) as error:
        st.error(f"Could not load course notes: {error}")
        return
    if not notes:
        st.info("You haven't uploaded any notes yet. Use Upload Course Notes or Digitize Board above to get started.")
        return

    st.caption("Choose Live Test on a note to schedule a test. Review the questions before publishing.")

    subjects_map = {}
    for n in notes:
        s_name = n.get("subject_name", "General")
        subjects_map.setdefault(s_name, []).append(n)

    for subj_name, subj_notes in subjects_map.items():
        st.subheader(subj_name)
        for note in subj_notes:
            with st.container(key=f"nx_teacher_note_{note['id']}"):
                with st.container(gap="xxsmall"):
                    st.markdown(f"**{note['title']}**")
                    if note.get("description"):
                        st.markdown(sanitize_mermaid_blocks(note["description"]))
                    st.caption(f"Uploaded: {note.get('created_at', '')} | Size: {note.get('file_size_kb', 0)} KB")
                with st.container(horizontal=True, gap="small"):
                    if st.button("Assessment", key=f"assessment_teacher_{note['id']}", icon=":material/assignment:"):
                        _teacher_note_assessment_dialog(note)
                    if st.button("Live Test", key=f"live_test_teacher_{note['id']}", icon=":material/timer:"):
                        _teacher_note_live_test_dialog(note)
                    try:
                        download = get_note_download(note)
                    except (APIError, RuntimeError, StorageApiError) as error:
                        st.error(f"Could not download this note: {error}")
                        download = None
                    if download:
                        file_bytes, file_name = download
                        st.download_button(
                            label="Download", icon=":material/download:",
                            data=file_bytes,
                            file_name=file_name,
                            mime=(
                                mimetypes.guess_type(file_name)[0]
                                or "application/octet-stream"
                            ),
                            key=f"dl_teacher_{note['id']}",
                            on_click="ignore",
                        )
                    if st.button("Delete", key=f"del_note_{note['id']}", icon=":material/delete:"):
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
        "Live Tests",
        "Create tests from course notes or private external uploads, then grade and publish results.",
        "Teacher tools",
    )
    st.caption("Students see only the published test. Review suggested marks before publishing written results.")
    if st.button(
        "Create standalone test",
        type="primary",
        icon=":material/add:",
        key="teacher_standalone_upload_test",
    ):
        _teacher_external_live_test_dialog(teacher_id)
    try:
        with st.spinner("Loading courses and exam schedules…"):
            subjects = get_teacher_subject(teacher_id)
            notes = get_notes_for_teacher(teacher_id)
            schedule = get_teacher_live_tests()
    except (APIError, PermissionError, RuntimeError) as error:
        st.error(f"Could not load your exam schedule: {error}")
        return

    by_note, standalone = {}, {}
    for test in schedule:
        if test.get("note_id") is None:
            standalone.setdefault(str(test["subject_id"]), []).append(test)
        else:
            by_note.setdefault(str(test["note_id"]), []).append(test)
    if not notes:
        st.info("No course notes yet. Use Create standalone test above to create a standalone test from a private upload.")

    for subject in subjects:
        tests = standalone.get(str(subject["subject_id"]), [])
        if tests:
            st.markdown(f"#### {escape(str(subject['name']))} · External source tests")
            for test in tests:
                render_teacher_test_panel(test, key_prefix="teacher_standalone_test")

    notes_by_subject = {}
    for note in notes:
        notes_by_subject.setdefault(note.get("subject_name", "General"), []).append(note)
    for subject_name, subject_notes in notes_by_subject.items():
        st.markdown(f"#### {escape(str(subject_name))}")
        for note in subject_notes:
            with st.container(key=f"nx_teacher_test_{note['id']}"):
                note_column, action_column = st.columns([3, 1], vertical_alignment="center")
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
                        "Manage",
                        key=f"teacher_live_test_dashboard_{note['id']}",
                        icon=":material/timer:",
                        width="stretch",
                    ):
                        _teacher_note_live_test_dialog(note)

                for test in by_note.get(str(note["id"]), []):
                    render_teacher_test_panel(test, key_prefix="teacher_dashboard_test")


def teacher_tab_take_attendance():
    teacher_id = st.session_state.teacher_data['teacher_id']
    _teacher_section_header(
        "Take Attendance",
        "Select a subject, upload classroom photos, and run face or voice attendance.",
        "Smart attendance",
    )
    st.session_state.setdefault("attendance_images", [])
    subjects = get_teacher_subject(teacher_id)
    if not subjects:
        st.info("Create a subject before taking attendance.")
        st.button("Manage Subjects", key="start_first_subject", on_click=st.session_state.update,
                  kwargs={"current_teacher_tab": "manage_subjects"})
        return
    subject_options = {f"{s['name']} ({s['subject_code']})": s['subject_id'] for s in subjects}
    with st.container(key="nx_attendance_inputs"):
        col1, col2 = st.columns(2, vertical_alignment="bottom", gap="medium")
        with col1:
            selected_subject_label = st.selectbox("Subject", options=list(subject_options))
        with col2:
            st.markdown("**Classroom Photos**")
            if st.button("Add Photos", key="nx_add_photos", width="stretch"):
                add_photos_dialog()
    selected_subject_id = subject_options[selected_subject_label]
    photos = st.session_state.attendance_images
    with st.container(key="nx_gallery"):
        if photos:
            with st.container(key="nx_photo_grid"):
                for idx, img in enumerate(photos):
                    st.image(img, width="stretch", caption=f"Photo {idx + 1}")
        else:
            show_html("teacher/photos_empty.html")
    has_photos = bool(photos)
    if len(photos) > 1:
        st.caption("Students who appear in more than one photo are counted once.")

    c1, c2, c3 = st.columns([1, 2, 2], gap="small")

    with c1:
        if st.button(
            "Clear",
            width="stretch",
            type="secondary",
            icon=":material/delete:",
            disabled=not has_photos,
        ):
            st.session_state.attendance_images = []
            st.rerun()

    with c2:

        if st.button(
            "Run Face Analysis",
            width="stretch",
            type="primary",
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
            "Voice Attendance",
            type="secondary",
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
    if st.button("Create New Subject", type="primary", icon=":material/add:"):
        create_subject_dialog(teacher_id)

    subjects = get_teacher_subject(teacher_id)
    if not subjects:
        st.info("No subjects found. Create one above.")
        return

    with st.container(key="nx_teacher_subjects"):
        for sub in subjects:
            with st.container(key=f"nx_teacher_course_{sub['subject_id']}"):
                Subject_card(
                    name=sub["name"], code=sub["subject_code"], section=sub.get("section"),
                    stats=[
                        ("", "enrolled students", sub["total_students"]),
                        ("", "attendance records", sub["total_attendance_records"]),
                    ],
                )
                with st.container(horizontal=True, gap="small"):
                    if st.button("Share subject code", key=f"share_{sub['subject_code']}", icon=":material/share:"):
                        share_subject_dialog(sub["name"], sub["subject_code"])
                    if st.button("Delete", key=f"delete_{sub['subject_id']}", icon=":material/delete:"):
                        confirm_delete_subject(sub["subject_id"], sub["name"], teacher_id)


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
    sessions = records_df.drop_duplicates(["ts_group", "Subject Code"]).sort_values("ts_group", ascending=False)
    options = {
        (row["ts_group"], row["Subject Code"]): f"{row['Subject Code']} · {row['Time']} · {row['Subject']}"
        for _, row in sessions.iterrows()
    }
    with st.container(key="nx_session_picker"):
        session_time, session_code = st.selectbox(
            "Session", list(options), format_func=options.get,
            key=f"attendance_detail_picker_{teacher_id}",
        )
    detail = records_df.loc[
        (records_df["ts_group"] == session_time) & (records_df["Subject Code"] == session_code),
        ["Student", "Registration Number", "is_present"],
    ]
    present = int(detail["is_present"].sum())
    show_html("student/metrics.html", metrics=[
        ("Total students", len(detail)), ("Present", present), ("Absent", len(detail) - present),
    ])
    st.html(render_html("teacher/roster.html", rows=detail.to_dict("records")))
    with st.expander("Search, sort or download this session"):
        table = detail.rename(columns={"is_present": "Status"})
        table["Status"] = table["Status"].map({True: "Present", False: "Absent"})
        st.dataframe(table, hide_index=True, width="stretch")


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



def _teacher_auth_hero(title, description):
    show_html("teacher/auth_heading.html", title=title, description=description)



# Tick locally so typing in the verification fields is uninterrupted. The only
# event sent to Streamlit asks the dialog to recheck the server deadline.
_reset_countdown = st.components.v2.component(
    "teacher_reset_countdown",
    html=render_html("teacher/reset_countdown.html"),
    css=read_asset("teacher/reset_countdown.css"),
    js=read_asset("teacher/reset_countdown.js"),
)


@st.dialog("Reset teacher password", width="medium")
def _teacher_forgot_password_dialog():
    pending_otp = st.session_state.get("password_reset_otp")
    if pending_otp and pending_otp.get("code"):
        st.session_state.pop("password_reset_otp", None)
        st.session_state.pop("password_reset_code", None)
        pending_otp = None
    if pending_otp and "teacher_reset_email" not in st.session_state:
        st.session_state["teacher_reset_email"] = pending_otp["email"]
    if not pending_otp:
        st.caption("Enter your email to receive a reset code. Codes expire in 10 minutes. You have five attempts.")
    reset_email = st.text_input(
        "Teacher email",
        placeholder="teacher@example.com",
        key="teacher_reset_email",
    )
    reset_email_normalized = reset_email.strip().lower()
    if pending_otp and pending_otp["email"] != reset_email_normalized:
        st.session_state.pop("password_reset_otp", None)
        st.session_state.pop("password_reset_code", None)
        pending_otp = None
        st.warning("The email address changed. Request a new reset code.")

    with st.container(key="nx_reset_actions", horizontal=True, horizontal_alignment="right"):
        if st.button("Cancel", key="teacher_reset_cancel"):
            st.rerun()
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
        send_label = "Resend code" if pending_otp else "Send reset code"
        send_area.button(send_label, type="primary", key="send_teacher_reset_code")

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

def _auth_home():
    st.session_state.update(login_type=None, teacher_login_type="login")
    st.session_state.pop("current_teacher_tab", None)


def _teacher_form(*, register):
    state = st.session_state
    with st.container(key="nx_auth"):
        portal_bar("register_back_home" if register else "loginbackbtn", _auth_home)
        with st.container(key="nx_auth_grid"):
            with st.container(key="nx_auth_copy"):
                if register:
                    _teacher_auth_hero("Create your teacher account",
                                       "Set up your workspace to manage classes and student attendance.")
                elif state.get("home_exam_role") == "teacher":
                    _teacher_auth_hero("Manage exams", "Sign in to schedule tests, grade submissions, and publish results.")
                else:
                    _teacher_auth_hero("Sign in to Teacher Space", "Manage attendance, subjects, and classroom learning.")
            with st.container(key="nx_auth_fields"):
                if register:
                    username_col, name_col = st.columns(2)
                    with username_col:
                        username = st.text_input("Username", key="teacher_register_username", placeholder="Your username")
                    with name_col:
                        name = st.text_input("Name", key="teacher_register_name", placeholder="Full name")
                prefix = "teacher_register" if register else "teacher_login"
                email = st.text_input("Email", key=f"{prefix}_email", placeholder="teacher@example.com")
                if register:
                    left, right = st.columns(2)
                    with left:
                        password = st.text_input("Password", type="password", placeholder="Enter password", key="teacher_register_password")
                    with right:
                        confirm = st.text_input("Confirm password", type="password", placeholder="Confirm password", key="teacher_register_password_confirm")
                    st.caption("Password must be at least 6 characters.")
                    if st.button("Register now", type="primary", width="stretch"):
                        success, message = register_teacher(username, name, email, password, confirm)
                        if success:
                            state.teacher_registration_message = message
                            state.teacher_login_type = "login"
                            st.rerun()
                        st.error(message)
                else:
                    password = st.text_input("Password", type="password", placeholder="Enter password", key="teacher_login_password")
                    if st.button("Login", type="primary", width="stretch"):
                        teacher = teacher_login(email, password)
                        if teacher:
                            state.teacher_data = teacher
                            st.rerun()
                        st.error("Invalid email or password.")
                st.button("Log in instead" if register else "Register instead", type="secondary", width="stretch",
                          on_click=state.update, kwargs={"teacher_login_type": "login" if register else "register"})
                if st.button("Forgot password?", key="open_teacher_password_reset", type="tertiary",
                             icon=":material/lock_reset:", width="stretch"):
                    _teacher_forgot_password_dialog()
    render_footer()


def teacher_screen_login():
    for key, show in (("teacher_registration_message", st.success),
                      ("teacher_registration_warning", st.warning),
                      ("teacher_password_reset_success", st.success)):
        if key in st.session_state:
            show(st.session_state.pop(key))
    if st.query_params.get("reset_token"):
        with st.container(key="teacher_reset_panel"):
            teacher_password_reset()
        render_footer()
        return
    _teacher_form(register=False)


def teacher_screen_register():
    _teacher_form(register=True)

  


    
