import csv
import hashlib
import io
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, time, timedelta
from html import escape
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import streamlit as st
import streamlit.components.v1 as components
from streamlit.logger import get_logger
from google.genai import errors
from httpx import RequestError
from postgrest.exceptions import APIError
from storage3.exceptions import StorageApiError

from src.ai.digitizer import digitize_blackboard_image, generate_study_notes
from src.ai.document_reader import extract_document_text
from src.ai.live_test_generator import MAX_TEST_SOURCE_CHARS, generate_live_test_questions
from src.database.live_tests_db import (
    begin_live_test,
    create_live_test,
    finish_live_test,
    get_student_live_tests,
    get_student_live_test_groups,
    get_teacher_live_test_review,
    get_teacher_live_tests,
    live_test_deadline,
    publish_live_test_results,
    save_ai_evaluations,
    save_live_test_progress,
)
from src.database.notes_db import create_note
from src.ai.gemini_grader import evaluate_theory_answer
from src.ui import UI_DIR, render_html, show_css


LOCAL_TIMEZONE = ZoneInfo("Asia/Kolkata")
logger = get_logger(__name__)
_monitor = components.declare_component(
    "course_live_test_monitor",
    path=str(UI_DIR / "live_test_monitor"),
)


def _new_draft_question(kind: str) -> dict:
    editor_id = uuid4().hex[:10]
    if kind == "theory":
        return {
            "_editor_id": editor_id,
            "type": "theory",
            "question": "",
            "model_answer": "",
            "key_points": [],
            "max_marks": 5.0,
            "word_limit": None,
        }
    return {
        "_editor_id": editor_id,
        "type": "mcq",
        "question": "",
        "options": ["", "", "", ""],
        "answer_index": 0,
        "marks": 1.0,
        "negative_marks": 0.0,
        "explanation": "",
    }


def _teacher_source_material(note: dict, note_text: str, teacher: dict) -> str:
    """Read a private test upload, falling back to the original note when removed."""
    note_id = str(note["id"])
    standalone = bool(note.get("_standalone_external"))
    upload_key = f"live_test_source_upload_{note_id}"
    digest_key = f"live_test_source_digest_{note_id}"
    source_key = f"live_test_source_text_{note_id}"
    extracted_key = f"live_test_source_editor_{note_id}"
    error_key = f"live_test_source_error_{note_id}"
    notes_key = f"live_test_generated_notes_{note_id}"
    notes_text_key = f"live_test_generated_notes_editor_{note_id}"
    notes_title_key = f"live_test_generated_notes_title_{note_id}"
    source_text = note_text.strip()

    if not standalone:
        st.caption(f"{note.get('subject_name', 'Course')} · {note.get('title', 'Course note')}")
    if standalone or not source_text:
        st.markdown("**Upload your syllabus or class notes to generate exam questions.**")
        panel = st.container(gap="small")
    else:
        panel = st.expander(
            "Upload a syllabus or different notes",
            expanded=bool(st.session_state.get(upload_key)),
            icon=":material/upload_file:",
        )

    with panel:
        uploaded_file = st.file_uploader(
            "Upload a syllabus or class notes",
            type=["pdf", "docx", "pptx", "txt", "md", "csv", "png", "jpg", "jpeg", "webp"],
            key=upload_key,
            label_visibility="collapsed",
        )
        if uploaded_file is not None:
            payload = uploaded_file.getvalue()
            digest = hashlib.sha256(payload).hexdigest()
            if st.session_state.get(digest_key) != digest:
                st.session_state[notes_key] = ""
                st.session_state[notes_text_key] = ""
                st.session_state[notes_title_key] = Path(uploaded_file.name).stem + " Study Notes"
                st.session_state.pop(error_key, None)
                try:
                    with st.spinner("Reading your file…"):
                        if Path(uploaded_file.name).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                            extracted = digitize_blackboard_image(payload, uploaded_file.type or "image/jpeg")
                        else:
                            extracted = extract_document_text(uploaded_file.name, payload)
                    if not extracted.strip():
                        raise ValueError("No readable text was found.")
                except Exception as error:
                    st.session_state[error_key] = str(error)
                    extracted = ""
                st.session_state[digest_key] = digest
                st.session_state[source_key] = extracted
                st.session_state[extracted_key] = extracted

            if error_key in st.session_state:
                st.error(f"Could not read this file. {st.session_state[error_key]} Remove it and try another file.")
                source_text = ""
            else:
                # An empty edit must leave the editor accessible so teachers can fix it.
                st.session_state.setdefault(extracted_key, st.session_state[source_key])
                with st.expander("Check and edit extracted text", icon=":material/description:"):
                    source_text = st.text_area(
                        "Text for question generation", key=extracted_key, height=160,
                    ).strip()
                st.session_state[source_key] = source_text
                if source_text:
                    st.caption(f"Ready to generate · {len(source_text):,} characters extracted")
                else:
                    st.warning("Enter text in the editor above or choose another file.")
        else:
            if st.session_state.pop(digest_key, None) is not None:
                for key in (source_key, extracted_key, error_key, notes_key, notes_text_key, notes_title_key):
                    st.session_state.pop(key, None)
            if standalone:
                st.caption("Use a PDF with selectable text, slides, a document or a clear photo. Students won’t see the file.")
            else:
                st.caption("Use a PDF with selectable text, slides, a document or a clear photo.")

    if not standalone and uploaded_file is None and source_text:
        st.caption("Questions will use the selected course note.")
    if len(source_text) > MAX_TEST_SOURCE_CHARS:
        st.warning(f"Only the first {MAX_TEST_SOURCE_CHARS:,} characters will be used. Put key topics first or upload a shorter file.")

    if not standalone:
        with st.expander("Create study notes from this material", expanded=bool(st.session_state.get(notes_key))):
            if notes_key in st.session_state and st.session_state[notes_key] is None:
                st.session_state[notes_text_key] = ""
                st.session_state[notes_key] = ""
            default_note_title = (
                Path(uploaded_file.name).stem + " Study Notes"
                if uploaded_file is not None else f"{note.get('title', 'Course')} Study Notes"
            )
            notes_title = st.text_input(
                "Course note title",
                value=default_note_title,
                key=notes_title_key,
            )
            if st.button(
                "Generate study notes with AI",
                key=f"generate_source_notes_{note_id}",
                disabled=not source_text,
            ):
                try:
                    with st.spinner("Turning the source into clear study notes…"):
                        generated_notes = generate_study_notes(source_text)
                except (RuntimeError, ValueError, errors.APIError) as error:
                    st.error(f"Could not create study notes: {error}")
                else:
                    st.session_state[notes_key] = generated_notes
                    st.session_state[notes_text_key] = generated_notes

            if st.session_state.get(notes_key):
                notes_text = st.text_area(
                    "Review and edit the notes before saving",
                    key=notes_text_key,
                    height=240,
                )
                if st.button("Save as course note", type="primary", key=f"save_source_notes_{note_id}"):
                    if not notes_title.strip() or not notes_text.strip():
                        st.error("Enter a title and note text before saving.")
                    else:
                        try:
                            create_note(
                                subject_id=note["subject_id"],
                                subject_name=note.get("subject_name", "Course"),
                                teacher_id=teacher.get("teacher_id") or teacher.get("id"),
                                teacher_name=teacher.get("name") or teacher.get("teacher_name") or "Teacher",
                                title=notes_title,
                                description=notes_text,
                                uploaded_file=uploaded_file,
                            )
                        except (APIError, PermissionError, RuntimeError, StorageApiError, ValueError, OSError) as error:
                            st.error(f"Could not save the course note: {error}")
                        else:
                            st.session_state[notes_key] = None
                            st.success("Study notes saved to this course. The uploaded source is attached when available.")
                            st.rerun()

    return source_text


_SETUP, _REVIEW, _PUBLISH = ("1 · Setup", "2 · Questions", "3 · Publish")


def _test_setup(note: dict, note_text: str, teacher: dict, draft: dict | None) -> dict | None:
    """Return a new draft only when generation or manual creation succeeds."""
    note_id = note["id"]
    source_text = _teacher_source_material(note, note_text, teacher)
    title = st.text_input(
        "Test title", value=draft["title"] if draft else "",
        placeholder="Unit 1 assessment", key=f"live_test_title_{note_id}",
    ).strip()
    topics_text = st.text_area(
        "Topics", value=", ".join(draft["topics"]) if draft else "",
        placeholder="Enter topics separated by commas or new lines",
        height=68, key=f"live_test_topics_{note_id}",
    )
    topics = [topic.strip() for topic in topics_text.replace("\n", ",").split(",") if topic.strip()]

    count_col, type_col, difficulty_col = st.columns(3)
    question_count = count_col.number_input(
        "Questions to generate", min_value=1, max_value=40, value=10,
        step=1, key=f"live_test_count_{note_id}",
    )
    question_mix = type_col.selectbox(
        "Question types", ["Mixed", "MCQ", "Theory"],
        key=f"live_test_mix_{note_id}",
    )
    difficulty = difficulty_col.selectbox(
        "Difficulty", ["Easy", "Medium", "Hard"], index=1,
        key=f"live_test_difficulty_{note_id}",
    )
    if draft:
        draft.update(title=title, topics=topics)
        st.caption("Changes to the title and topics apply to your draft. Generating again replaces its questions.")
    elif not title or not topics:
        st.caption("Enter a title and at least one topic to continue. You can write questions without a file.")
    elif not source_text:
        st.caption("Upload a readable syllabus or notes for AI generation, or write your own questions.")

    generate_col, manual_col = st.columns(2)
    generate_clicked = generate_col.button(
        "Regenerate questions" if draft else "Generate questions",
        type="primary", icon=":material/auto_awesome:",
        key=f"generate_live_test_{note_id}",
        disabled=not title or not topics or not source_text, width="stretch",
    )
    if draft:
        if manual_col.button("Review draft", icon=":material/edit_note:", width="stretch",
                             key=f"resume_live_test_{note_id}"):
            return draft
    elif manual_col.button(
        "Write manually", icon=":material/edit_note:", key=f"manual_live_test_{note_id}",
        disabled=not title or not topics, width="stretch",
    ):
        return {
            "draft_id": uuid4().hex[:10], "title": title, "topics": topics,
            "questions": [_new_draft_question("mcq")],
        }

    if generate_clicked:
        try:
            with st.spinner("Creating and checking the test questions…"):
                questions = generate_live_test_questions(
                    note_text=source_text, topics=topics, question_count=int(question_count),
                    difficulty=difficulty, question_mix=question_mix,
                )
        except (RuntimeError, ValueError, errors.APIError) as error:
            st.error(f"Could not generate the test: {error}")
        else:
            return {
                "draft_id": uuid4().hex[:10], "title": title, "topics": topics,
                "questions": [{**q, "_editor_id": uuid4().hex[:10]} for q in questions],
            }
    return None


def _review_test_questions(note: dict, draft: dict) -> None:
    draft_id = draft["draft_id"]
    reviewed_questions = []
    draft_action = None
    for index, question in enumerate(draft["questions"]):
        kind = question.get("type", "mcq")
        question_label = "MCQ" if kind == "mcq" else "Theory"
        with st.expander(f"Question {index + 1} · {question_label}", expanded=index == 0):
            question_key = f"live_test_q_{note['id']}_{draft_id}_{question['_editor_id']}"
            type_col, marks_col = st.columns(2)
            type_choice = type_col.selectbox(
                "Question type", ["MCQ", "Theory"],
                index=0 if kind == "mcq" else 1,
                key=f"{question_key}_type",
            )
            question_text = st.text_area(
                "Question", value=question.get("question", ""), key=f"{question_key}_text", height=74
            )
            if type_choice == "MCQ":
                options = []
                initial_options = question.get("options") or ["", "", "", ""]
                for row in (0, 2):
                    for offset, column in enumerate(st.columns(2)):
                        option_index = row + offset
                        options.append(column.text_input(
                            f"Option {chr(65 + option_index)}",
                            value=initial_options[option_index],
                            key=f"{question_key}_option_{option_index}",
                        ))
                correct_label = st.selectbox(
                    "Correct answer", ["A", "B", "C", "D"],
                    index=int(question.get("answer_index", 0)),
                    key=f"{question_key}_answer",
                )
                marks = marks_col.number_input(
                    "Maximum marks", min_value=0.5, max_value=100.0,
                    value=float(question.get("marks", question.get("points", 1))),
                    step=0.5, key=f"{question_key}_marks",
                )
                negative_enabled = st.checkbox(
                    "Use negative marking for a wrong answer",
                    value=float(question.get("negative_marks", 0)) > 0,
                    key=f"{question_key}_negative_enabled",
                )
                negative_marks = 0.0
                if negative_enabled:
                    negative_marks_key = f"{question_key}_negative_marks"
                    default_negative_marks = max(
                        0.5,
                        min(float(question.get("negative_marks", 0.5)) or 0.5, float(marks)),
                    )
                    try:
                        saved_negative_marks = float(
                            st.session_state.get(negative_marks_key, default_negative_marks)
                        )
                    except (TypeError, ValueError):
                        saved_negative_marks = default_negative_marks
                    st.session_state[negative_marks_key] = max(
                        0.5, min(saved_negative_marks, float(marks))
                    )
                    negative_marks = st.number_input(
                        "Marks deducted for a wrong answer",
                        min_value=0.5, max_value=float(marks),
                        step=0.5, key=negative_marks_key,
                    )
                explanation = st.text_area(
                    "Teacher explanation", value=question.get("explanation", ""),
                    key=f"{question_key}_explanation", height=70,
                )
                reviewed_questions.append({
                    "type": "mcq", "question": question_text.strip(),
                    "options": [option.strip() for option in options],
                    "answer_index": "ABCD".index(correct_label),
                    "marks": marks, "negative_marks": negative_marks,
                    "explanation": explanation.strip(),
                })
            else:
                max_marks = marks_col.number_input(
                    "Maximum marks", min_value=0.5, max_value=100.0,
                    value=float(question.get("max_marks", question.get("marks", 5))),
                    step=0.5, key=f"{question_key}_max_marks",
                )
                model_answer = st.text_area(
                    "Model answer", value=question.get("model_answer", ""),
                    key=f"{question_key}_model_answer",
                )
                key_points_text = st.text_area(
                    "Key points or keywords (one per line)",
                    value="\n".join(question.get("key_points", [])),
                    key=f"{question_key}_key_points",
                )
                word_limit_enabled = st.checkbox(
                    "Set a word limit",
                    value=question.get("word_limit") is not None,
                    key=f"{question_key}_word_limit_enabled",
                )
                word_limit = None
                if word_limit_enabled:
                    word_limit = st.number_input(
                        "Word limit", min_value=1, max_value=5000,
                        value=int(question.get("word_limit") or 500), step=10,
                        key=f"{question_key}_word_limit",
                    )
                reviewed_questions.append({
                    "type": "theory", "question": question_text.strip(),
                    "max_marks": max_marks, "model_answer": model_answer.strip(),
                    "key_points": [line.strip() for line in key_points_text.splitlines() if line.strip()],
                    "word_limit": int(word_limit) if word_limit is not None else None,
                })

            with st.container(horizontal=True, gap="small"):
                move_up = st.button("Move up", key=f"{question_key}_up", disabled=index == 0)
                move_down = st.button(
                    "Move down", key=f"{question_key}_down",
                    disabled=index >= len(draft["questions"]) - 1,
                )
                delete_question = st.button("Delete", key=f"{question_key}_delete", icon=":material/delete:")
            if delete_question:
                draft_action = ("delete", index)
            if move_up or move_down:
                draft_action = ("move", index - 1 if move_up else index + 1, index)

    draft["questions"] = [
        {**item, "_editor_id": draft_item["_editor_id"]}
        for item, draft_item in zip(reviewed_questions, draft["questions"])
    ]
    if draft_action:
        if draft_action[0] == "delete":
            draft["questions"].pop(draft_action[1])
        else:
            _, target, index = draft_action
            draft["questions"][target], draft["questions"][index] = (
                draft["questions"][index], draft["questions"][target]
            )
        st.rerun(scope="fragment")
    add_mcq_col, add_theory_col = st.columns(2)
    if add_mcq_col.button("Add MCQ", icon=":material/add:", key=f"add_mcq_{draft_id}", width="stretch"):
        draft["questions"].append(_new_draft_question("mcq"))
        st.rerun(scope="fragment")
    if add_theory_col.button("Add theory question", icon=":material/add:", key=f"add_theory_{draft_id}", width="stretch"):
        draft["questions"].append(_new_draft_question("theory"))
        st.rerun(scope="fragment")


def _publish_test(note: dict, draft: dict) -> None:
    note_id = note["id"]
    draft_id = draft["draft_id"]
    reviewed_questions = draft["questions"]
    today = datetime.now(LOCAL_TIMEZONE).date()
    st.markdown("**Test schedule · India time (IST)**")
    date_col, time_col, duration_col = st.columns(3)
    test_date = date_col.date_input(
        "Start date", value=today + timedelta(days=1), min_value=today,
        key=f"live_test_date_{note_id}",
    )
    test_time = time_col.time_input(
        "Start time", value=time(9, 0), format="12h", key=f"live_test_time_{note_id}",
    )
    duration_minutes = duration_col.number_input(
        "Duration (minutes)", min_value=15, max_value=480, value=60,
        step=15, key=f"live_test_minutes_{note_id}",
    )
    local_start = datetime.combine(test_date, test_time, tzinfo=LOCAL_TIMEZONE)
    local_deadline = local_start + timedelta(minutes=duration_minutes)
    if st.checkbox("Set a different submission deadline", key=f"live_test_custom_deadline_{note_id}"):
        end_date_col, end_time_col = st.columns(2)
        deadline_date = end_date_col.date_input(
            "End date", value=local_deadline.date(), min_value=today,
            key=f"live_test_deadline_date_{note_id}",
        )
        deadline_time = end_time_col.time_input(
            "End time", value=local_deadline.time(), format="12h",
            key=f"live_test_deadline_time_{note_id}",
        )
        local_deadline = datetime.combine(deadline_date, deadline_time, tzinfo=LOCAL_TIMEZONE)
    st.caption(
        f"Submissions close on {local_deadline.strftime('%d %b %Y at %I:%M %p')} IST. "
        "Students who start late have until this deadline or the end of their timer, whichever comes first."
    )
    show_mcq_correct_answers = st.checkbox(
        "Show correct MCQ answers after results are published",
        key=f"show_live_test_answers_{note_id}_{draft_id}",
    )
    st.caption("Publishing adds this test to Live Tests for students enrolled in this course.")
    if st.button(
        "Publish live test", type="primary", icon=":material/send:",
        key=f"publish_live_test_{note_id}_{draft_id}", width="stretch",
    ):
        if not draft["title"] or not draft["topics"]:
            st.error("Add a test title and at least one topic in Setup before publishing.")
        elif local_start <= datetime.now(LOCAL_TIMEZONE):
            current_time = datetime.now(LOCAL_TIMEZONE).strftime("%d %b %Y, %I:%M %p")
            st.error(
                f"That start time has passed. Choose a future date and time in "
                f"India time. Current time: {current_time}."
            )
        elif local_deadline <= local_start:
            st.error("Choose a submission deadline later than the test start time.")
        elif local_deadline <= datetime.now(LOCAL_TIMEZONE):
            st.error("Choose a submission deadline in the future.")
        elif not reviewed_questions:
            st.error("Add at least one question before publishing.")
        elif any(
            not question["question"]
            or (
                question["type"] == "mcq"
                and any(not option for option in question["options"])
            )
            or (
                question["type"] == "theory"
                and not question["model_answer"]
            )
            for question in reviewed_questions
        ):
            st.error("Complete each question, all MCQ options, and every theory model answer before publishing.")
        else:
            try:
                create_live_test(
                    note=note,
                    title=draft["title"],
                    topics=draft["topics"],
                    scheduled_start=local_start,
                    scheduled_end=local_deadline,
                    duration_minutes=duration_minutes,
                    questions=[{k: v for k, v in question.items() if k != "_editor_id"} for question in reviewed_questions],
                    show_mcq_correct_answers=show_mcq_correct_answers,
                )
            except (APIError, PermissionError, RuntimeError, ValueError) as error:
                st.error(f"Could not publish the live test: {error}")
            else:
                st.session_state.pop(f"live_test_draft_{note_id}", None)
                st.success("Standalone live test published for this course." if note.get("_standalone_external") else "Live test published in this course.")
                st.rerun()


def _teacher_live_test_tab(note: dict, note_text: str) -> None:
    teacher = st.session_state.get("teacher_data") or {}
    teacher_id = teacher.get("teacher_id") or teacher.get("id")
    if teacher_id is None or str(note.get("teacher_id")) != str(teacher_id):
        st.error("Log in as this course's teacher to schedule a live test.")
        return

    note_id = note["id"]
    draft_key = f"live_test_draft_{note_id}"
    tab_key = f"nx_test_builder_{note_id}"
    draft = st.session_state.get(draft_key)
    # Keep all three tab bodies mounted so uploads and in-progress edits survive navigation.
    next_tab = st.session_state.pop(f"{tab_key}_next", None)
    if next_tab:
        st.session_state[tab_key] = next_tab
    setup, review, publish = st.tabs([_SETUP, _REVIEW, _PUBLISH], key=tab_key, on_change="rerun")
    with setup:
        new_draft = _test_setup(note, note_text, teacher, draft)
        if new_draft:
            st.session_state[draft_key] = new_draft
            st.session_state[f"{tab_key}_next"] = _REVIEW
            st.rerun(scope="fragment")

    if draft:
        with review:
            summary = st.empty()
            st.caption("Check the wording, answers and marks before scheduling your test.")
            _review_test_questions(note, draft)
            if st.button(
                "Continue to schedule", type="primary", icon=":material/calendar_month:",
                width="stretch", key=f"live_test_continue_{note_id}", disabled=not draft["questions"],
            ):
                st.session_state[f"{tab_key}_next"] = _PUBLISH
                st.rerun(scope="fragment")
        details = render_html(
            "live_test/draft.html", title=draft["title"], topics=draft["topics"],
            question_count=len(draft["questions"]),
            marks=sum(q.get("max_marks", q.get("marks", 0)) for q in draft["questions"]),
        )
        summary.html(details)
        with publish:
            st.html(details)
            _publish_test(note, draft)
    else:
        review.info("Go to Setup to generate questions or write your own, then review them here.")
        publish.info("Create your questions in Setup before scheduling this test.")

    standalone = bool(note.get("_standalone_external"))
    try:
        tests = get_teacher_live_tests(
            note_id=None if standalone else str(note_id),
            subject_id=note["subject_id"] if standalone else None,
        )
    except (APIError, PermissionError, RuntimeError) as error:
        st.error(f"Could not load course live tests: {error}")
        return
    if tests:
        label = "Standalone tests for this course" if standalone else "Scheduled tests for this note"
        with st.expander(f"{label} ({len(tests)})", icon=":material/event:"):
            for test in tests:
                render_teacher_test_panel(test, key_prefix="course_test", in_dialog=True)


def _session_header(test: dict, deadline: datetime, *, course: str = "", phase: str = "") -> None:
    start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
    labels = {
        "open": "Open now", "upcoming": "Upcoming", "closed": "Closed",
        "in_progress": "In progress", "submitted": "Submitted", "released": "Results ready",
        "expired": "Expired", "cancelled": "Cancelled",
    }
    date_format = "%d %b %Y · %I:%M %p"
    st.html(render_html(
        "live_test/session.html", title=test["title"] if phase else "", course=course,
        phase=phase, label=labels.get(phase, ""), topics=test.get("topics") or [],
        start=start.astimezone(LOCAL_TIMEZONE).strftime(date_format),
        deadline=deadline.astimezone(LOCAL_TIMEZONE).strftime(date_format),
        duration=int(test["duration_minutes"]),
    ))


@st.fragment
def render_teacher_test_panel(test: dict, *, key_prefix: str, in_dialog: bool = False) -> None:
    """Keep closed reviews lightweight and rerun just one panel on interaction."""
    start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
    start_local = start.astimezone(LOCAL_TIMEZONE)
    key = f"{key_prefix}_{test['id']}"
    panel = st.expander(
        f"{test['title']} · {start_local.strftime('%d %b %Y, %I:%M %p')} IST",
        key=f"{key}_panel", on_change="rerun",
    )
    if not panel.open:
        return
    with panel:
        _session_header(test, live_test_deadline(test))
        try:
            with st.spinner("Loading submissions…"):
                full_test, attempts = get_teacher_live_test_review(str(test["id"]))
        except (APIError, PermissionError, RuntimeError, ValueError) as error:
            st.error(f"Could not load student marks: {error}")
            return
        if not attempts:
            st.caption("No students have started this test yet.")
            return

        submitted = sum(row.get("status") == "submitted" for row in attempts)
        if not in_dialog:
            if submitted:
                st.success(f"{submitted} submitted test{'s' if submitted != 1 else ''} · marks saved")
            else:
                st.info("Students have started, but no tests have been submitted yet.")
        rows = []
        for attempt in attempts:
            score = attempt.get("score")
            result = {
                "Student": attempt.get("student_name", "Student"),
                "Status": attempt.get("status"),
                "Mark": f"{score}%" if score is not None else
                        (attempt.get("grading_status") or "Pending teacher review").replace("_", " ").title(),
                "Submitted": attempt.get("submitted_at"),
            }
            if in_dialog:
                result["Started"] = attempt.get("started_at")
                result["Cancellation"] = attempt.get("cancel_reason")
            rows.append(result)
        st.dataframe(rows, hide_index=True, width="stretch")
        render_teacher_live_test_review(full_test, attempts, key_prefix=key)


def _build_live_test_report_csv(test: dict, attempts: list[dict]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([
        "Student", "Attempt status", "Overall score %", "Grading status", "Question #",
        "Type", "Question", "Student answer", "Model answer", "AI marks", "Final marks",
        "Maximum marks", "AI confidence", "Feedback", "Key points covered", "Key points missed",
    ])
    questions = test.get("questions", [])
    for attempt in attempts:
        if attempt.get("status") != "submitted":
            continue
        answers = attempt.get("answers") or []
        ai_evaluations = attempt.get("ai_evaluations") or []
        final_marks = attempt.get("final_marks") or []
        for index, question in enumerate(questions):
            kind = question.get("type", "mcq")
            answer = answers[index].get("answer") if index < len(answers) else None
            if kind == "mcq":
                options = question.get("options", [])
                student_answer = options[answer] if isinstance(answer, int) and answer < len(options) else ""
                model_answer = options[question["answer_index"]] if question.get("answer_index") is not None else ""
                max_marks = question.get("marks", question.get("points", 1))
            else:
                student_answer = answer or ""
                model_answer = question.get("model_answer", "")
                max_marks = question.get("max_marks", 5)
            ai = ai_evaluations[index] if index < len(ai_evaluations) else {}
            final = final_marks[index] if index < len(final_marks) else {}
            writer.writerow([
                attempt.get("student_name", "Student"), attempt.get("status"), attempt.get("score"),
                attempt.get("grading_status"), index + 1, kind, question.get("question"),
                student_answer, model_answer, ai.get("marks_awarded"), final.get("marks_awarded"),
                max_marks, ai.get("confidence"), final.get("feedback") or ai.get("feedback"),
                "; ".join(ai.get("key_points_covered") or []),
                "; ".join(ai.get("key_points_missed") or []),
            ])
    return output.getvalue().encode("utf-8-sig")


def render_teacher_live_test_review(test: dict, attempts: list[dict], *, key_prefix: str) -> None:
    submitted = [attempt for attempt in attempts if attempt.get("status") == "submitted"]
    if not submitted:
        return
    st.markdown("##### Review student submissions")
    if any(question.get("type") == "theory" for question in test.get("questions", [])):
        st.caption("Review suggested marks for written answers before publishing results.")
    if test.get("results_published"):
        st.success("Results are published to students. You can revise marks and republish.")
    for attempt in submitted:
        student_name = attempt.get("student_name", "Student")
        grading_status = attempt.get("grading_status", "pending_manual_review")
        with st.expander(f"{student_name} · {grading_status.replace('_', ' ').title()}"):
            answers = attempt.get("answers") or []
            ai_evaluations = attempt.get("ai_evaluations") or []
            final_marks = attempt.get("final_marks") or []
            for index, question in enumerate(test.get("questions", [])):
                kind = question.get("type", "mcq")
                answer_record = answers[index] if index < len(answers) else {"answer": None}
                student_answer = answer_record.get("answer") if isinstance(answer_record, dict) else answer_record
                ai = ai_evaluations[index] if index < len(ai_evaluations) else {}
                final = final_marks[index] if index < len(final_marks) else {}
                maximum = float(question.get("max_marks", 5) if kind == "theory" else question.get("marks", question.get("points", 1)))
                with st.container(border=True):
                    st.markdown(f"**Question {index + 1} · {kind.upper()} · {maximum:g} marks**")
                    st.write(question.get("question", ""))
                    answer_col, model_col = st.columns(2)
                    if kind == "mcq":
                        options = question.get("options", [])
                        selected = options[student_answer] if isinstance(student_answer, int) and student_answer < len(options) else "Not answered"
                        answer_col.markdown(f"**Student answer**\n\n{selected}")
                        correct = options[question["answer_index"]] if isinstance(question.get("answer_index"), int) else "—"
                        model_col.markdown(f"**Correct answer**\n\n{correct}")
                    else:
                        answer_col.markdown(f"**Student answer**\n\n{student_answer or '_No answer_'}")
                        model_col.markdown(f"**Model answer**\n\n{question.get('model_answer', '')}")
                        if question.get("key_points"):
                            st.caption("Key points: " + ", ".join(question["key_points"]))
                    if kind == "theory":
                        if ai.get("status") == "pending_manual_review":
                            st.warning("AI grading needs manual review. Enter the mark and feedback below.")
                        elif ai.get("confidence") == "low":
                            st.warning("Low AI confidence. Please review this mark before publishing.")
                        elif ai.get("confidence") == "medium":
                            st.info("Medium AI confidence. Review the suggested mark before publishing.")
                        st.caption(
                            f"AI mark: {ai.get('marks_awarded') if ai.get('marks_awarded') is not None else 'Pending'} / {maximum:g} · "
                            f"Confidence: {ai.get('confidence', 'pending')}"
                        )
                        if ai.get("feedback"):
                            st.write("AI feedback: " + ai["feedback"])
                        if ai.get("key_points_covered"):
                            st.caption("Covered: " + ", ".join(ai["key_points_covered"]))
                        if ai.get("key_points_missed"):
                            st.caption("Missed: " + ", ".join(ai["key_points_missed"]))
                    min_mark = -float(question.get("negative_marks", 0)) if kind == "mcq" else 0.0
                    suggested = final.get("marks_awarded", ai.get("marks_awarded"))
                    if suggested is None:
                        suggested = 0.0
                    suggested = min(max(float(suggested), min_mark), maximum)
                    st.number_input(
                        "Teacher-approved marks",
                        min_value=min_mark,
                        max_value=maximum,
                        value=suggested,
                        step=0.5,
                        key=f"{key_prefix}_mark_{attempt['id']}_{index}",
                    )
                    st.text_area(
                        "Teacher-approved feedback",
                        value=final.get("feedback") or ai.get("feedback", ""),
                        key=f"{key_prefix}_feedback_{attempt['id']}_{index}",
                    )

    show_answers = st.checkbox(
        "Allow students to see correct MCQ answers after results are published",
        value=bool(test.get("show_mcq_correct_answers", False)),
        key=f"{key_prefix}_show_mcq_answers",
    )
    if st.button("Publish results", type="primary", key=f"{key_prefix}_publish_results"):
        finals_by_attempt = {}
        for attempt in submitted:
            entries = []
            for index, _question in enumerate(test.get("questions", [])):
                entries.append({
                    "marks_awarded": st.session_state.get(
                        f"{key_prefix}_mark_{attempt['id']}_{index}", 0.0
                    ),
                    "feedback": st.session_state.get(
                        f"{key_prefix}_feedback_{attempt['id']}_{index}", ""
                    ),
                })
            finals_by_attempt[str(attempt["id"])] = entries
        try:
            publish_live_test_results(
                str(test["id"]), finals_by_attempt, show_mcq_correct_answers=show_answers
            )
        except (APIError, PermissionError, RuntimeError, ValueError) as error:
            st.error(f"Could not publish the test results: {error}")
        else:
            st.success("Results published. Students can now see their marks and feedback.")
            st.rerun()
    st.download_button(
        "Download full results CSV",
        data=_build_live_test_report_csv(test, attempts),
        file_name=f"live-test-{test['id']}-results.csv",
        mime="text/csv",
        key=f"{key_prefix}_download_csv",
    )


def _grade_theory_answers(test_id: str, student_id: str, questions: list[dict], answers: list[dict]) -> None:
    jobs = []
    results = []
    for index, (question, answer) in enumerate(zip(questions, answers)):
        if question.get("type", "mcq") != "theory" or not str(answer.get("answer") or "").strip():
            continue
        jobs.append((index, question, str(answer["answer"])))
    if not jobs:
        return
    with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as executor:
        futures = {
            executor.submit(
                evaluate_theory_answer,
                question_index=index,
                question=question,
                student_answer=answer,
                max_marks=float(question.get("max_marks", 5)),
            ): index
            for index, question, answer in jobs
        }
        for future in as_completed(futures):
            index = futures[future]
            try:
                results.append(future.result())
            except Exception as error:
                results.append({
                    "question_index": index,
                    "status": "pending_manual_review",
                    "marks_awarded": None,
                    "feedback": "AI grading failed; please review this answer manually.",
                    "key_points_covered": [],
                    "key_points_missed": [],
                    "confidence": "low",
                    "audit": {
                        "question_index": index,
                        "model": "gemini-3.1-flash-lite",
                        "prompt": "",
                        "response": "",
                        "elapsed_ms": 0,
                        "status": "error",
                        "error": str(error)[:1000],
                    },
                })
    audit_entries = [result.pop("audit", {}) for result in results]
    save_ai_evaluations(test_id, student_id, results, audit_entries)


def _render_student_test_results(test: dict, attempt: dict) -> None:
    results = test.get("result_questions") or []
    mcq_rows = [row for row in results if row.get("type") == "mcq"]
    theory_rows = [row for row in results if row.get("type") == "theory"]
    mcq_awarded = sum(float(row.get("marks_awarded") or 0) for row in mcq_rows)
    theory_awarded = sum(float(row.get("marks_awarded") or 0) for row in theory_rows)
    mcq_max = sum(float(row.get("max_marks") or 0) for row in mcq_rows)
    theory_max = sum(float(row.get("max_marks") or 0) for row in theory_rows)
    st.success(f"Results published · Total score: {attempt.get('score', 0)}%")
    mcq_col, theory_col = st.columns(2)
    mcq_col.metric("MCQ marks", f"{mcq_awarded:g} / {mcq_max:g}")
    theory_col.metric("Theory marks", f"{theory_awarded:g} / {theory_max:g}")
    st.markdown("#### Question-by-question results")
    for index, row in enumerate(results):
        with st.expander(
            f"Question {index + 1} · {row.get('marks_awarded', 0):g} / {row.get('max_marks', 0):g} marks"
        ):
            st.markdown(f"**{row.get('question', '')}**")
            if row.get("type") == "mcq":
                st.write(f"Your answer: {row.get('student_option') or 'Not answered'}")
                if row.get("correct_option"):
                    st.write(f"Correct answer: {row['correct_option']}")
            else:
                st.write("Your answer:")
                st.write(row.get("student_answer") or "No answer submitted.")
            if row.get("feedback"):
                st.info(row["feedback"])


def _exam_event(entry: dict, event: dict, student_id: int | str) -> dict:
    """Process a single event. Test and student identity always come from the server."""
    test_id = entry["test_id"]
    action = event.get("action")
    if action == "back":
        st.session_state.pop("examspace_entry", None)
        st.rerun()
        return {}
    if entry.get("finished"):
        if action == "stopped" and entry.pop("grade_pending", False):
            try:
                _grade_theory_answers(
                    test_id, str(student_id), entry["questions"], entry["final_answers"]
                )
            except (APIError, RuntimeError, ValueError, PermissionError, RequestError):
                # The submission is already saved and can be reviewed by the teacher.
                entry["manual_review"] = True
        return {"status": "finished", "outcome": entry["finished"],
                "manual_review": entry.get("manual_review", False)}

    if action == "verify":
        entry.pop("access", None)
        session = begin_live_test(test_id, student_id, event.get("frame"))
        verification = session["verification"]
        if verification["verified"] is not True or str(verification["matched_face_id"]) != str(student_id):
            raise PermissionError("Verification did not match the signed-in student. Please try again.")
        entry["access"] = uuid4().hex
        entry["questions"] = session["questions"]
        # Send only the sanitized question set, never the raw attempt or face profile.
        return {
            "status": "open", "access": entry["access"], "title": session["title"],
            "course_code": session["course_code"], "ends_at": session["ends_at"],
            "server_time": session["server_time"],
            "questions": session["questions"], "answers": session["answers"],
            "verified": verification["verified"],
            "matched_face_id": verification["matched_face_id"],
            "match_distance": verification["distance"],
            "match_threshold": verification["threshold"],
        }
    if action == "clear":
        # A late success after a browser timeout must not leave an active grant.
        entry.pop("access", None)
        entry.pop("questions", None)
        return {"status": "cleared"}
    if not entry.get("access") or event.get("access") != entry["access"]:
        raise PermissionError("Verify your face before opening this test.")
    if action == "opened":
        logger.info("exam_dashboard_acknowledged user_id=%s test_id=%s", student_id, test_id)
        return {"status": "ready", "server_time": datetime.now(LOCAL_TIMEZONE).isoformat()}
    answers = event.get("answers")
    if not isinstance(answers, list) or len(answers) != len(entry["questions"]):
        raise ValueError("Could not read all answers. Please try again.")
    if action == "save":
        save_live_test_progress(test_id, student_id, answers)
        return {"status": "saved"}
    if action not in ("submitted", "cancelled", "expired"):
        raise ValueError("Unknown exam action.")
    reason = str(event.get("reason") or "")[:500] if action == "cancelled" else None
    result = finish_live_test(test_id, student_id, answers, status=action, cancel_reason=reason)
    entry["finished"] = result["status"]
    entry["grade_pending"] = result["status"] == "submitted" and result.get("grading_status") == "checking"
    if entry["grade_pending"]:
        entry["final_answers"] = result["answers"]
    entry.pop("access", None)
    return {"status": "finished", "outcome": result["status"]}


@st.fragment
def _exam_room() -> None:
    student = st.session_state.get("student_data") or {}
    entry = st.session_state.get("examspace_entry")
    if not entry or str(student.get("student_id")) != entry["student_id"]:
        st.session_state.pop("examspace_entry", None)
        st.rerun()
        return

    key = entry["widget_key"]
    event = st.session_state.get(key)
    if isinstance(event, dict) and event.get("id") and event["id"] != entry.get("last_id"):
        logger.info(
            "exam_component_event user_id=%s action=%s event_id=%s session_before=%s",
            str(student["student_id"]), event.get("action"), event["id"],
            {"student_data": bool(student), "exam_entry": bool(entry),
             "access": bool(entry.get("access")), "widget_event": True},
        )
        try:
            reply = _exam_event(entry, event, student["student_id"])
        except (PermissionError, ValueError) as error:
            logger.warning(
                "exam_component_event_blocked user_id=%s action=%s error=%s",
                str(student["student_id"]), event.get("action"), error,
            )
            reply = {"status": "error", "message": str(error)}
        except (APIError, RuntimeError, OSError, RequestError, KeyError, TypeError, AttributeError):
            logger.exception(
                "exam_component_event_failed user_id=%s action=%s event_id=%s",
                str(student["student_id"]), event.get("action"), event["id"],
            )
            reply = {"status": "error", "message": "The exam service could not complete this step. Please retry."}
        if event.get("action") == "verify" and reply["status"] == "error":
            entry.pop("access", None)
            reply["verified"] = False
        entry["last_id"] = event["id"]
        entry["reply"] = reply
        logger.info(
            "exam_component_reply user_id=%s action=%s event_id=%s status=%s verified=%s session_after=%s",
            str(student["student_id"]), event.get("action"), event["id"], reply.get("status"),
            reply.get("verified"),
            {"student_data": bool(st.session_state.get("student_data")),
             "exam_entry": bool(st.session_state.get("examspace_entry")),
             "access": bool(entry.get("access")),
             "dashboard_section": st.session_state.get(
                 f"student_dashboard_section_{student['student_id']}"
             )},
        )

    _monitor(
        key=key, default=None, title=entry["title"], student_name=student.get("name") or "Student",
        student_id=str(student["student_id"]),
        duration=entry["duration"], resuming=entry["resuming"],
        reply_id=entry.get("last_id"), reply=entry.get("reply"),
    )


def render_exam_entry() -> bool:
    entry = st.session_state.get("examspace_entry")
    if not entry:
        return False
    student = st.session_state.get("student_data") or {}
    if str(student.get("student_id")) != entry["student_id"]:
        st.session_state.pop("examspace_entry", None)
        return False
    show_css("live_test/layout.css")
    with st.container(key="examspace_room"):
        _exam_room()
    return True


def _student_live_test_tab(note: dict) -> None:
    student = st.session_state.get("student_data") or {}
    student_id = student.get("student_id")
    if student_id is None:
        st.error("Log in as a student to access course live tests.")
        return
    try:
        tests = get_student_live_tests(
            str(note["id"]), note["subject_id"], student_id,
        )
    except (APIError, PermissionError, RuntimeError, ValueError) as error:
        st.error(f"Could not load live tests for this course: {error}")
        return
    if not tests:
        st.info("There are no live tests scheduled for this course note.")
        return

    for test in tests:
        _render_student_live_test_card(test, student_id)


def _test_phase(test: dict) -> str:
    attempt = test.get("attempt") or {}
    if attempt.get("status") == "submitted" and attempt.get("results_published"):
        return "released"
    return attempt.get("status") or test["availability"]


def _render_student_live_test_card(test: dict, student_id: int | str, course: str = "") -> None:
    attempt = test.get("attempt") or {}
    duration_minutes = int(test["duration_minutes"])
    deadline = datetime.fromisoformat(test["ends_at"].replace("Z", "+00:00"))
    with st.container(key=f"nx_live_card_{test['id']}"):
        _session_header(test, deadline, course=course, phase=_test_phase(test))
        if test.get("availability") == "open" and not attempt:
            notification_key = f"live_test_started_toast_{test['id']}_{student_id}"
            if not st.session_state.get(notification_key):
                st.toast(f"{test['title']} has started. You can take it now.", icon="🔔")
                st.session_state[notification_key] = True
        if attempt.get("status") == "submitted":
            if attempt.get("results_published"):
                with st.expander("View marks and feedback"):
                    _render_student_test_results(test, attempt)
            else:
                status = (attempt.get("grading_status") or "").replace("_", " ").title()
                if status in {"Checking", "Pending Manual Review"}:
                    st.caption("Your answers are being reviewed.")
                else:
                    st.caption("Your marks will appear here when your teacher publishes them.")
        elif attempt.get("status") == "cancelled":
            st.error(f"Attempt cancelled: {attempt.get('cancel_reason') or 'monitoring detected an interruption'}.")
        elif attempt.get("status") == "expired":
            st.caption("The time for this attempt has ended.")
        elif test["availability"] == "closed":
            st.caption("The submission deadline has passed.")
        elif test["availability"] == "open":
            attempt_text = "Resume test" if attempt.get("status") == "in_progress" else "Start live test"
            st.html(render_html("live_test/instructions.html"))
            _start_controls(str(test["id"]), student_id, attempt_text, test["title"], duration_minutes)


@st.fragment
def _start_controls(test_id: str, student_id: int | str, attempt_text: str, title: str, duration: int) -> None:
    with st.container(key=f"nx_live_start_{test_id}", horizontal=True, vertical_alignment="center"):
        acknowledge = st.checkbox(
            "I have read and understand the test instructions.",
            key=f"live_test_ack_{test_id}_{student_id}", width="content",
        )
        start = st.button(
            attempt_text, type="primary", key=f"begin_live_test_{test_id}_{student_id}",
            disabled=not acknowledge,
        )
    if start:
        # No attempt, timer or question download until server-side face matching succeeds.
        st.session_state["examspace_entry"] = {
            "student_id": str(student_id), "test_id": test_id, "title": title,
            "duration": duration, "resuming": attempt_text == "Resume test",
            "widget_key": f"examspace_{uuid4().hex}",
        }
        st.session_state[f"student_dashboard_section_{student_id}"] = "live_tests"
        logger.info("exam_entry_requested user_id=%s test_id=%s resuming=%s session_after=setup",
                    student_id, test_id, st.session_state["examspace_entry"]["resuming"])
        st.rerun()


@st.fragment(run_every="15s")
def _render_student_schedule(student_id: int | str) -> None:
    try:
        with st.spinner("Loading your exam schedule…"):
            scheduled_groups = get_student_live_test_groups(student_id)
    except (APIError, PermissionError, RuntimeError, ValueError) as error:
        st.error(f"Could not load your course tests: {error}")
        return
    if not scheduled_groups:
        st.info("No live tests have been scheduled for your enrolled courses yet.")
        return

    # Show actionable tests first, even when they belong to different course notes.
    active, upcoming, past = [], [], []
    for course, tests in scheduled_groups:
        for test in tests:
            phase = _test_phase(test)
            if phase in ("open", "in_progress"):
                active.append((course, test))
            elif phase == "upcoming":
                upcoming.append((course, test))
            else:
                past.append((course, test))

    def render_sessions(sessions, *, newest_first=False):
        def start_time(item):
            return datetime.fromisoformat(item[1]["scheduled_start"].replace("Z", "+00:00"))

        for course, test in sorted(sessions, key=start_time, reverse=newest_first):
            _render_student_live_test_card(test, student_id, course)

    render_sessions(active)
    render_sessions(upcoming)
    if past:
        with st.expander(f"Previous tests and results ({len(past)})", expanded=not (active or upcoming)):
            render_sessions(past, newest_first=True)


def render_student_live_tests() -> None:
    student_id = (st.session_state.get("student_data") or {}).get("student_id")
    if student_id is None:
        st.error("Log in as a student to access course live tests.")
        return
    _render_student_schedule(student_id)


def render_live_test_tab(note: dict, note_text: str = "") -> None:
    if st.session_state.get("teacher_data"):
        _teacher_live_test_tab(note, note_text)
    elif st.session_state.get("student_data"):
        st.markdown("### Live Tests")
        st.caption(
            "Live tests are separate from regular assessments. Submitted multiple-choice "
            "tests are marked automatically, and the score is shared with your teacher."
        )
        _student_live_test_tab(note)
    else:
        st.info("Log in as a teacher or student to access course live tests.")
