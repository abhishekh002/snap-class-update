from io import BytesIO
from streamlit.logger import get_logger
from src.database.notes_db import get_note_download, get_notes_for_student
from src.components.dialog_ai_chat import open_ai_chat_dialog, open_ai_learning_dialog
from src.components.dialog_telegram import clear_telegram_link, dashboard_telegram_button
from src.components.dialog_interactive_reader import interactive_reader_dialog
from src.components.live_test import render_exam_entry, render_student_live_tests
from src.components.markdown_utils import sanitize_mermaid_blocks
from src.components.gpa_forecaster import render_gpa_forecaster
from src.components.study_buddy_matcher import render_study_buddy_matcher
from src.database.assessments_db import get_student_dashboard_assessments

import numpy as np
import mimetypes
import streamlit as st
from PIL import Image
from supabase import PostgrestAPIError as APIError

from src.components.footer import render_footer
from src.database.db import (
    create_student,
    get_all_students,
    get_student_attendance,
    get_students_subjects,
    update_student_voice_embedding,
    update_student_face_embedding,
    unenroll_student_to_subject,
)
from src.pipelines.face_pipeline import (
    get_face_embeddings,
    predict_attendance,
    train_classifier,
)
from src.pipelines.voice_pipeline import get_voice_embedding
from src.ui import midnight, portal_bar, render_html, show_html

from src.components.dialog_enroll import enroll_dialog


logger = get_logger(__name__)


def _student_home():
    state = st.session_state
    clear_telegram_link()
    state.update(is_logged_in=False, user_role=None, login_type=None)
    for key in ("student_data", "pending_student_photo", "home_exam_role", "student_face_editor"):
        state.pop(key, None)


def student_dashboard():
    student = st.session_state.get("student_data")
    if student is None:
        _student_home()
        st.rerun()
    state = st.session_state
    student_id = student["student_id"]
    nav_key = f"student_dashboard_section_{student_id}"
    sections = {
        "subjects": "Enrolled Subjects", "assessments": "Assessments",
        "live_tests": "Live Tests", "learning": "Learning Hub", "settings": "Settings",
    }
    if state.get("home_exam_role") == "student":
        state.pop("home_exam_role")
        state[nav_key] = "live_tests"
    if state.get(nav_key) not in sections:
        state[nav_key] = "subjects"
    section = state[nav_key]

    with st.container(key="nx_dashboard"):
        with st.container(key="nx_rail"):
            show_html("student/welcome.html", student_name=student.get("name") or "Student",
                      student_registration=student.get("registration_number") or "Pending setup")
            dashboard_telegram_button()
            with st.container(key="nx_navigation"):
                for name, label in sections.items():
                    st.button(label, key=f"student_nav_{nav_key}_{name}_{student_id}",
                              icon=":material/settings:" if name == "settings" else None,
                              type="primary" if name == section else "tertiary", width="stretch",
                              on_click=state.update, kwargs={nav_key: name})
            with st.container(key="nx_rail_actions"):
                st.button("Back to Home", key="student_dashboard_back_home", width="stretch",
                          on_click=_student_home)

        with st.container(key="nx_content"):
            with st.container(key="nx_section_title", horizontal=True, vertical_alignment="center"):
                st.html(render_html("student/title.html", title=sections[section]), width="content")
                if st.button("Nexus AI Study Hub", key="student_top_ai_btn", type="primary"):
                    open_ai_learning_dialog(audience="student")
            if section == "settings":
                _student_settings(student)
            else:
                _student_dashboard_sections(student)
    render_footer()


def _update_face(student, photo):
    """Only replace the signed-in student's profile after a one-to-one match."""
    if photo is None:
        st.warning("Capture a photo before saving.")
        return
    image = np.asarray(Image.open(photo).convert("RGB"))
    with st.spinner("Checking your photo…"):
        try:
            matches, _, count = predict_attendance(image)
            student_id = student["student_id"]
            if count != 1 or {str(i) for i in matches} != {str(student_id)}:
                st.error("Use one clear photo that matches your signed-in profile.")
                return
            encodings = get_face_embeddings(image)
            if len(encodings) != 1:
                st.warning("Please retake the photo with just your face in the frame.")
                return
            embedding = encodings[0].tolist()
            if not update_student_face_embedding(student_id, embedding):
                st.error("Your face profile could not be saved.")
                return
            st.session_state.student_data["face_embedding"] = embedding
            train_classifier()
        except (APIError, RuntimeError, ValueError):
            st.error("Could not update your face profile. Try again.")
            return
    st.session_state.pop("student_face_editor", None)
    st.toast("Face profile updated.")
    st.rerun()


def _student_settings(student):
    with st.container(key="nx_settings_profile"):
        show_html("student/profile.html", student=student)
    with st.container(key="nx_settings_face"):
        st.subheader("Face profile")
        st.write("Take a clear, single-face photo to verify your identity and update your face profile.")
        editing = st.session_state.get("student_face_editor", False)
        photo = st.camera_input("New face photo", key="student_face_update") if editing else None
        with st.container(key="nx_face_actions", horizontal=True, vertical_alignment="center"):
            st.caption("One face required · Verified before saving")
            st.button("Cancel" if editing else "Update face", key="edit_student_face",
                      on_click=st.session_state.update, kwargs={"student_face_editor": not editing})
            if st.button("Save new face", type="primary", disabled=photo is None):
                _update_face(student, photo)
    with st.container(key="nx_settings_voice"):
        st.subheader("Voice profile")
        st.write("Record a short sentence to save or update your voice sample.")
        _voice_profile(student["student_id"])
    with st.container(key="nx_settings_account"):
        st.subheader("Account")
        st.write("Sign out of your current student session.")
        st.button("Log out", key="student_logout", on_click=_student_home)


def _voice_profile(student_id):
    with st.container(key="nx_voice_actions", horizontal=True, vertical_alignment="center"):
        voice_recording = st.audio_input(
            "Record voice sample", label_visibility="collapsed",
            key=f"student_voice_setup_{student_id}",
        )
        save = st.button(
            "Save voice profile", type="primary", disabled=voice_recording is None,
            key=f"save_student_voice_{student_id}",
        )
    if save and voice_recording is not None:
        try:
            voice_embedding = get_voice_embedding(voice_recording.getvalue())
            if voice_embedding is None:
                st.error("Could not create a voice profile. Please record again.")
            elif update_student_voice_embedding(student_id, voice_embedding):
                st.session_state.student_data["voice_embedding"] = voice_embedding
                st.toast("Voice profile saved.")
                st.rerun()
            else:
                st.error("The voice profile was not saved. Please try again.")
        except APIError as error:
            st.error(f"Could not save your voice profile: {error.message}")
        except (RuntimeError, ValueError) as error:
            st.error(f"Could not process the recording: {error}")


def _student_dashboard_sections(student_data):
    student_id = student_data["student_id"]
    main_nav_key = f"student_dashboard_section_{student_id}"
    hub_nav_key = f"student_learning_section_{student_id}"
    if hub_nav_key not in st.session_state:
        st.session_state[hub_nav_key] = "notes"

    def _student_nav_button(label, section, state_key, active, icon):
        st.button(
            label,
            key=f"student_nav_{state_key}_{section}_{student_id}",
            icon=icon,
            type="primary" if active == section else "secondary",
            width="content",
            on_click=st.session_state.update, kwargs={state_key: section},
        )

    section = st.session_state[main_nav_key]
    if section == "live_tests":
        with st.container(key="student_exam_schedule"):
            render_student_live_tests()
        return

    if section == "assessments" or (section == "learning" and st.session_state[hub_nav_key] == "notes"):
        try:
            student_notes = get_notes_for_student(student_id)
        except (APIError, PermissionError, RuntimeError) as error:
            st.error(f"Could not load course notes: {error}")
            student_notes = []

    if st.session_state[main_nav_key] == "learning":
        learning_subject_nodes = get_students_subjects(student_id)
        learning_logs = get_student_attendance(student_id)
        learning_stats = {}
        for attendance_log in learning_logs:
            subject_id = attendance_log.get(
                "subject_id", attendance_log.get("subjects_id")
            )
            if subject_id is None:
                continue
            stats = learning_stats.setdefault(
                str(subject_id), {"total": 0, "attended": 0}
            )
            stats["total"] += 1
            if attendance_log.get("is_present"):
                stats["attended"] += 1
        subjects_stats_list = []
        enrolled_subjects_data = []
        for subject_node in learning_subject_nodes:
            subject = subject_node.get("subjects")
            if not subject:
                continue
            subject_stats = learning_stats.get(
                str(subject["subject_id"]), {"total": 0, "attended": 0}
            )
            subjects_stats_list.append({
                "subject_id": subject["subject_id"],
                "name": subject["name"],
                "code": subject["subject_code"],
                "section": subject.get("section", ""),
                "total": subject_stats["total"],
                "attended": subject_stats["attended"],
            })
            enrolled_subjects_data.append(subject)

        with st.container(key="nx_learning_tabs", horizontal=True):
            for label, section, icon in [
                ("Course Notes", "notes", ":material/description:"),
                ("Grade Impact Simulator", "impact", ":material/monitoring:"),
                ("Study Buddy Matcher", "buddy", ":material/group:"),
                ("Voice Profile", "voice", ":material/graphic_eq:"),
            ]:
                _student_nav_button(label, section, hub_nav_key, st.session_state[hub_nav_key], icon)

    if st.session_state[main_nav_key] == "learning" and st.session_state[hub_nav_key] == "voice":
        st.subheader(
            "Set up voice attendance"
            if not student_data.get("voice_embedding")
            else "Update voice profile"
        )
        st.write(
            "Record a short phrase in a quiet place. Your voice profile will be "
            "saved to this student account."
        )
        _voice_profile(student_id)

    if st.session_state[main_nav_key] == "assessments":
        try:
            assessments = get_student_dashboard_assessments(
                student_id, student_notes
            )
        except (APIError, PermissionError, RuntimeError) as error:
            st.error(f"Could not load assessments: {error}")
        else:
            if not assessments:
                st.info("No assessments have been assigned to your enrolled subjects yet.")
            else:
                seen_key = f"seen_assessment_ids_{student_id}"
                seen_ids = set(st.session_state.get(seen_key, []))
                new_assessments = [
                    assessment
                    for assessment in assessments
                    if str(assessment["id"]) not in seen_ids
                ]
                if new_assessments:
                    st.info(
                        f"You have {len(new_assessments)} new assessment"
                        f"{'s' if len(new_assessments) != 1 else ''}."
                    )
                    if st.button(
                        "Clear assessment notice",
                        key=f"clear_assessment_notice_{student_id}",
                    ):
                        seen_ids.update(
                            str(assessment["id"]) for assessment in assessments
                        )
                        st.session_state[seen_key] = list(seen_ids)
                        st.rerun()

                notes_by_id = {str(note["id"]): note for note in student_notes}
                for assessment in assessments:
                    with st.container(key=f"student_assessment_{assessment['id']}", horizontal=True,
                                      vertical_alignment="center"):
                        with st.container(gap="xxsmall"):
                            st.markdown(f"**{assessment['title']}**")
                            st.caption(
                                f"{assessment['subject_name']} · Due {assessment['due_date']} · "
                                f"Max score {assessment['max_score']}"
                            )
                            if assessment.get("instructions"):
                                st.write(assessment["instructions"])
                        note = notes_by_id.get(str(assessment["note_id"]))
                        if note and st.button(
                            "Open Assessment",
                            key=f"student_dashboard_assessment_{assessment['id']}",
                        ):
                            interactive_reader_dialog(note)
                        elif not note:
                            st.info(
                                "Open this subject's course notes to access the assessment."
                            )

    if st.session_state[main_nav_key] == "subjects":
        _enrolled_subjects(student_id)
        return

    if st.session_state[main_nav_key] == "learning" and st.session_state[hub_nav_key] == "impact":
        if subjects_stats_list:
            render_gpa_forecaster(subjects_stats_list)
        else:
            st.info("Enroll in a subject to use the attendance simulator.")

    if st.session_state[main_nav_key] == "learning" and st.session_state[hub_nav_key] == "buddy":
        if enrolled_subjects_data:
            render_study_buddy_matcher(enrolled_subjects_data, student_id)
        else:
            st.info("Enroll in a subject to find study partners.")

    if st.session_state[main_nav_key] == "learning" and st.session_state[hub_nav_key] == "notes":
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            st.html(render_html("student/notes.html"), width="content")
            if st.button("Study & Discuss", icon=":material/auto_awesome:", key="student_notes_ai_btn"):
                open_ai_learning_dialog(audience="student")

        if not student_notes:
            st.info("No study notes have been uploaded yet for your enrolled subjects.")
        else:
            notes_by_subject = {}
            for n in student_notes:
                notes_by_subject.setdefault(n["subject_name"], []).append(n)

            for s_name, s_notes in notes_by_subject.items():
                st.subheader(s_name)
                for note in s_notes:
                    with st.container(key=f"student_note_{note['id']}"):
                        with st.container(gap="xxsmall"):
                            st.markdown(f"**{note['title']}**")
                            if note.get("description"):
                                st.markdown(sanitize_mermaid_blocks(note["description"]))
                            st.caption(f"Teacher: {note.get('teacher_name')} | Uploaded: {note.get('created_at')} | {note.get('file_size_kb', 0)} KB")
                        with st.container(horizontal=True, gap="small"):
                            if st.button("Interactive Reader", key=f"read_student_{note['id']}", type="primary", icon=":material/menu_book:"):
                                interactive_reader_dialog(note)
                            try:
                                download = get_note_download(note)
                            except Exception as error:
                                st.error(f"Could not download this file: {error}")
                                download = None
                            if download:
                                data_bytes, file_name = download
                                st.download_button(
                                    label="Download", icon=":material/download:",
                                    data=data_bytes,
                                    file_name=file_name,
                                    mime=(
                                        mimetypes.guess_type(file_name)[0]
                                        or "application/octet-stream"
                                    ),
                                    key=f"dl_student_{note['id']}",
                                    on_click="ignore",
                                )
                            if st.button("Ask AI Tutor", key=f"ask_ai_{note['id']}", icon=":material/auto_awesome:"):
                                open_ai_chat_dialog(
                                    initial_prompt=f"Can you explain the key concepts of '{note['title']}' for the subject '{note['subject_name']}'? Overview: {note.get('description', '')}",
                                    audience="student",
                                )


def _enrolled_subjects(student_id):
    with st.spinner("Loading your enrolled subjects…"):
        subjects = [node["subjects"] for node in get_students_subjects(student_id) if node.get("subjects")]
        logs = get_student_attendance(student_id)
        try:
            assessments = len(get_student_dashboard_assessments(student_id, get_notes_for_student(student_id))) if subjects else 0
        except (APIError, PermissionError, RuntimeError):
            assessments = "—"
    histories = {str(subject["subject_id"]): [] for subject in subjects}
    for row in logs:
        subject_id = str(row.get("subject_id", row.get("subjects_id")))
        if subject_id in histories:
            histories[subject_id].append(row)
    total = sum(len(history) for history in histories.values())
    attended = sum(bool(log.get("is_present")) for history in histories.values() for log in history)
    overall = f"{100 * attended / total:.1f}%" if total else "—"
    show_html("student/metrics.html", metrics=[
        ("Total subjects", len(subjects)), ("Overall attendance", overall), ("Assessments", assessments)
    ])
    with st.container(key="nx_enrollment", horizontal=True, vertical_alignment="center"):
        st.write("Your active courses and attendance")
        if st.button("Quick Enrollment", key="nx_join_course"):
            enroll_dialog()
    if not subjects:
        st.info("You are not enrolled in any subjects yet.")
        return

    with st.container(key="nx_subjects"):
        for subject in subjects:
            subject_id = subject["subject_id"]
            history = sorted(histories[str(subject_id)], key=lambda row: row.get("logged_at") or "", reverse=True)
            count = len(history)
            present = sum(bool(log.get("is_present")) for log in history)
            attendance = f"{100 * present / count:.1f}%" if count else "—"
            with st.container(key=f"nx_course_{subject_id}"):
                show_html("student/subjects.html", subject=subject, history=history,
                          below_minimum=count > 0 and present / count < 0.75,
                          metrics=[("Total classes", count), ("Attended", present), ("Attendance", attendance)])
                with st.popover("Course options"):
                    if st.button("Unenroll from this subject", key=f"unenroll_{subject_id}"):
                        unenroll_student_to_subject(student_id, subject_id)
                        st.toast(f"You have been unenrolled from {subject['name']}.")
                        st.rerun()


def student_screen():
    if render_exam_entry():
        return
    if st.session_state.get("student_data") is not None:
        midnight("student-dashboard")
        student_dashboard()
        return

    capture = st.session_state.get("pending_student_photo")
    if capture is not None:
        midnight("student-register")
        _registration(capture)
    else:
        midnight("student-login")
        _face_login()
    render_footer()


def _face_login():
    with st.container(key="student_auth_panel"):
        portal_bar("student_face_back_home", _student_home)
        show_html("student/sign_in.html", exam_entry=st.session_state.get("home_exam_role") == "student")
        with st.container(key="face-login-camera"):
            photo = st.camera_input("Capture photo", label_visibility="collapsed", key="nx_login_photo")
            show_html("student/photo_tips.html")
        if photo is None:
            return
        status = st.empty()

        def face_status(title, description, tone="warning"):
            status.html(render_html("student/face_state.html", title=title, description=description, tone=tone))

        face_status("Scanning face", "Matching your photo against enrolled profiles.", "scanning")
        try:
            image = np.asarray(Image.open(BytesIO(photo.getvalue())).convert("RGB"))
            matches, _, count = predict_attendance(image, login_logger=logger)
        except (APIError, RuntimeError, ValueError, OSError):
            logger.exception("student_login_face_match_failed result=error")
            face_status("Scan unavailable", "Retake your photo or try again in a moment.")
            return
        matched_ids = [str(match_id) for match_id in matches]
        logger.info(
            "student_login_face_match matched_face_ids=%s face_count=%d result=%s",
            matched_ids, count,
            "matched" if len(matched_ids) == 1 and count == 1 else "blocked",
        )
        if not count:
            face_status("No face detected", "Centre your face inside the guide and try again.")
        elif count > 1:
            face_status("Multiple faces", "Make sure only one person is visible in the frame.")
        elif matches:
            student_id = next(iter(matches))
            student = next((row for row in get_all_students()
                            if str(row.get("student_id")) == str(student_id)), None)
            if not student:
                face_status("Profile unavailable", "Please retake the photo.")
                return
            logger.info(
                "student_login_session_before user_id=%s student_data=%s",
                str(student_id), bool(st.session_state.get("student_data")),
            )
            st.session_state.update(is_logged_in=True, user_role="student", student_data=student)
            logger.info(
                "student_login_session_after user_id=%s student_data=%s user_role=%s",
                str(student["student_id"]), bool(st.session_state.get("student_data")),
                st.session_state.get("user_role"),
            )
            st.toast(f"Welcome back, {student['name']}!")
            st.rerun()
        else:
            face_status("Face not recognized", "Retake your photo or create a student profile.", "unknown")
            if st.button("Continue to registration", type="primary", key="nx_new_student"):
                st.session_state.pending_student_photo = photo.getvalue()
                st.rerun()


def _registration(capture):
    image = np.asarray(Image.open(BytesIO(capture)).convert("RGB"))
    with st.container(key="student_registration_panel"):
        show_html("student/registration.html")
        with st.container(key="nx_register_grid"):
            with st.container(key="nx_register_photo"):
                st.image(capture, width="stretch")
                show_html("student/registration_tips.html")
                if st.button("Retake photo", key="nx_retake", width="stretch"):
                    st.session_state.pop("pending_student_photo", None)
                    st.rerun()
            with st.container(key="nx_register_fields"):
                new_name = st.text_input("Full Name", placeholder="Enter your full name", key="student_register_name")
                registration_number = st.text_input("Registration Number", placeholder="Enter your registration number",
                                                     key="student_registration_number")
                with st.container(key="student_voice_enrollment"):
                    show_html("student/voice_label.html")
                    st.caption("Record a short sentence to enable voice verification.")
                    audio_data = st.audio_input("Voice Sample (optional)", label_visibility="collapsed", key="nx_register_voice")
                if st.button("Create Account", type="primary", width="stretch"):
                    if not new_name.strip() or not registration_number.strip():
                        st.warning("Enter your name and registration number.")
                        return
                    with st.spinner("Creating profile…"):
                        encodings = get_face_embeddings(image)
                        if len(encodings) != 1:
                            st.error("Retake your photo with just your face in the frame.")
                            return
                        try:
                            voice = get_voice_embedding(audio_data.getvalue()) if audio_data is not None else None
                            result = create_student(new_name.strip(), registration_number=registration_number.strip(),
                                                    face_embedding=encodings[0].tolist(), voice_embedding=voice)
                        except (RuntimeError, ValueError, APIError):
                            st.error("Could not create your profile. Check your details and recording, then try again.")
                            return
                        if not result:
                            st.error("Could not create the student profile.")
                            return
                        st.session_state.pop("pending_student_photo", None)
                        train_classifier()
                        st.session_state.update(is_logged_in=True, user_role="student", student_data=result[0])
                        st.toast("Student profile created.")
                        st.rerun()
