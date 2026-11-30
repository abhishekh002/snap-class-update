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
from google.genai import errors
from postgrest.exceptions import APIError
from storage3.exceptions import StorageApiError

from src.ai.digitizer import digitize_blackboard_image, generate_study_notes
from src.ai.document_reader import extract_document_text
from src.ai.live_test_generator import generate_live_test_questions
from src.database.live_tests_db import (
    begin_live_test,
    create_live_test,
    finish_live_test,
    get_student_live_tests,
    get_student_live_test_subjects,
    get_teacher_live_test_attempts,
    get_teacher_live_tests,
    live_test_deadline,
    publish_live_test_results,
    save_ai_evaluations,
    save_live_test_progress,
)
from src.database.notes_db import create_note
from src.ai.gemini_grader import MAX_STUDENT_ANSWER_CHARS, evaluate_theory_answer


LOCAL_TIMEZONE = ZoneInfo("Asia/Kolkata")
_monitor = components.declare_component(
    "course_live_test_monitor",
    path=str(Path(__file__).resolve().parent / "live_test_monitor"),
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
    """Upload and extract teacher-provided source material for tests or course notes."""
    note_id = str(note["id"])
    upload_key = f"live_test_source_upload_{note_id}"
    digest_key = f"live_test_source_digest_{note_id}"
    source_key = f"live_test_source_text_{note_id}"
    extracted_key = f"live_test_source_editor_{note_id}"
    notes_key = f"live_test_generated_notes_{note_id}"
    notes_text_key = f"live_test_generated_notes_editor_{note_id}"
    notes_title_key = f"live_test_generated_notes_title_{note_id}"

    panel_open = bool(st.session_state.get(upload_key)) or bool(st.session_state.get(notes_key))
    source_text = note_text.strip()
    uploaded_file = None
    with st.expander("Use external material (optional)", expanded=panel_open):
        st.caption(
            "The uploaded source is private to teachers; only your reviewed test is shared with students."
            if note.get("_standalone_external")
            else "Upload a source for AI test questions, or turn it into a course note."
        )
        uploaded_file = st.file_uploader(
            "Upload external material",
            type=["pdf", "docx", "pptx", "txt", "md", "csv", "png", "jpg", "jpeg", "webp"],
            key=upload_key,
            help="PDF, Word, PowerPoint, TXT, Markdown, CSV, and common image files are supported. Scanned PDFs need OCR first.",
        )
        if uploaded_file is not None:
            payload = uploaded_file.getvalue()
            digest = hashlib.sha256(payload).hexdigest()
            if st.session_state.get(digest_key) != digest:
                st.session_state[notes_key] = ""
                st.session_state[notes_text_key] = ""
                st.session_state[notes_title_key] = Path(uploaded_file.name).stem + " Study Notes"
                try:
                    if Path(uploaded_file.name).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                        mime_type = uploaded_file.type or "image/jpeg"
                        extracted = digitize_blackboard_image(payload, mime_type)
                    else:
                        extracted = extract_document_text(uploaded_file.name, payload)
                except Exception as error:
                    st.session_state[digest_key] = digest
                    st.session_state[source_key] = ""
                    st.error(f"Could not read {uploaded_file.name}: {error}")
                else:
                    st.session_state[digest_key] = digest
                    st.session_state[source_key] = extracted
                    st.session_state[extracted_key] = extracted
            source_text = st.session_state.get(source_key, "")
            if source_text:
                source_text = st.text_area(
                    "Review extracted text used by AI",
                    key=extracted_key,
                    height=160,
                    help="Text may be shortened to fit the AI context when generating test questions.",
                ).strip()
                st.session_state[source_key] = source_text
                st.caption(f"{len(source_text):,} readable characters from {uploaded_file.name}")
        elif source_text:
            st.caption(f"Using the current course note as the source · {len(source_text):,} characters.")

        if notes_key in st.session_state and st.session_state[notes_key] is None:
            st.session_state[notes_text_key] = ""
            st.session_state[notes_key] = ""

        if not note.get("_standalone_external"):
            if notes_key in st.session_state and st.session_state[notes_key] is None:
                st.session_state[notes_text_key] = ""
                st.session_state[notes_key] = ""
            st.markdown("##### Convert source into course notes")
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


def _teacher_live_test_tab(note: dict, note_text: str) -> None:
    teacher = st.session_state.get("teacher_data") or {}
    teacher_id = teacher.get("teacher_id") or teacher.get("id")
    if teacher_id is None or str(note.get("teacher_id")) != str(teacher_id):
        st.error("Log in as this course's teacher to schedule a live test.")
        return

    st.markdown("#### Schedule a course test")
    st.caption(
        "Create MCQ and written Theory questions manually, or generate a mixed draft with AI. "
        "Review and edit every question, answer key, model answer, and mark value before publishing."
    )
    source_text = _teacher_source_material(note, note_text, teacher)
    now_local = datetime.now(LOCAL_TIMEZONE)
    local_today = now_local.date()
    title = st.text_input("Test title", key=f"live_test_title_{note['id']}")
    topics_text = st.text_area(
        "Topics to include (separate topics with commas or new lines)",
        key=f"live_test_topics_{note['id']}",
        placeholder="For example: Photosynthesis, cellular respiration, energy transfer",
    )
    schedule_col, duration_col, count_col = st.columns(3)
    with schedule_col:
        test_date = st.date_input(
            "Test date",
            value=local_today + timedelta(days=1),
            min_value=local_today,
            key=f"live_test_date_{note['id']}",
        )
        test_time = st.time_input(
            "Start time (India time)",
            value=time(9, 0),
            format="12h",
            key=f"live_test_time_{note['id']}",
        )
    with duration_col:
        duration_hours = st.number_input(
            "Duration (hours)", min_value=0.25, max_value=8.0, value=1.0,
            step=0.25, key=f"live_test_duration_{note['id']}"
        )
    with count_col:
        question_count = st.number_input(
            "AI question count", min_value=1, max_value=40, value=10,
            step=1, key=f"live_test_count_{note['id']}"
        )
    default_deadline = datetime.combine(test_date, test_time, tzinfo=LOCAL_TIMEZONE) + timedelta(
        minutes=int(round(float(duration_hours) * 60))
    )
    st.markdown("**Test availability end**")
    deadline_date_col, deadline_time_col = st.columns(2)
    with deadline_date_col:
        deadline_date = st.date_input(
            "End date",
            value=default_deadline.date(),
            min_value=local_today,
            key=f"live_test_deadline_date_{note['id']}",
        )
    with deadline_time_col:
        deadline_time = st.time_input(
            "End time (India time)",
            value=default_deadline.time().replace(tzinfo=None),
            format="12h",
            key=f"live_test_deadline_time_{note['id']}",
        )
    st.caption(
        "Students can start and submit only before this date and time. "
        "After it passes, students who did not take the test will see “You missed this test.”"
    )
    generate_col, type_col, difficulty_col = st.columns(3)
    with type_col:
        question_mix = st.selectbox(
            "AI question types", ["Mixed", "MCQ", "Theory"],
            key=f"live_test_mix_{note['id']}",
        )
    with difficulty_col:
        difficulty = st.selectbox(
            "AI difficulty", ["Easy", "Medium", "Hard"], index=1,
            key=f"live_test_difficulty_{note['id']}",
        )

    topics = [
        topic.strip()
        for topic in topics_text.replace("\n", ",").split(",")
        if topic.strip()
    ]
    draft_key = f"live_test_draft_{note['id']}"
    with generate_col:
        generate_clicked = st.button(
            "Generate with AI",
            type="primary",
            key=f"generate_live_test_{note['id']}",
            disabled=not title.strip() or not topics or not source_text,
            width="stretch",
        )
    manual_col, _ = st.columns([1, 2])
    with manual_col:
        manual_clicked = st.button(
            "Create questions manually",
            key=f"manual_live_test_{note['id']}",
            disabled=not title.strip() or not topics,
            width="stretch",
        )

    if generate_clicked:
        try:
            with st.spinner("Creating and checking the test questions…"):
                questions = generate_live_test_questions(
                    note_text=source_text,
                    topics=topics,
                    question_count=int(question_count),
                    difficulty=difficulty,
                    question_mix=question_mix,
                )
        except (RuntimeError, ValueError, errors.APIError) as error:
            st.error(f"Could not generate the test: {error}")
        else:
            st.session_state[draft_key] = {
                "draft_id": uuid4().hex[:10],
                "title": title.strip(),
                "topics": topics,
                "questions": [
                    {**question, "_editor_id": uuid4().hex[:10]}
                    for question in questions
                ],
            }
    elif manual_clicked:
        st.session_state[draft_key] = {
            "draft_id": uuid4().hex[:10],
            "title": title.strip(),
            "topics": topics,
            "questions": [_new_draft_question("mcq")],
        }

    draft = st.session_state.get(draft_key)
    if draft:
        for question in draft["questions"]:
            question.setdefault("_editor_id", uuid4().hex[:10])
            question.setdefault("type", "mcq")
        st.session_state[draft_key] = draft
        st.markdown("#### Review and edit test questions")
        st.caption(
            f"{len(draft['questions'])} questions · set the type, marks, and order before publishing · "
            f"{', '.join(draft['topics'])}"
        )
        draft_id = draft["draft_id"]
        reviewed_questions = []
        draft_action = None
        for index, question in enumerate(draft["questions"]):
            kind = question.get("type", "mcq")
            with st.expander(f"Question {index + 1} · {kind.upper()}", expanded=index == 0):
                question_key = f"live_test_q_{note['id']}_{draft_id}_{question['_editor_id']}"
                type_choice = st.selectbox(
                    "Question type", ["MCQ", "Theory"],
                    index=0 if kind == "mcq" else 1,
                    key=f"{question_key}_type",
                )
                question_text = st.text_area(
                    "Question", value=question.get("question", ""), key=f"{question_key}_text"
                )
                if type_choice == "MCQ":
                    options = [
                        st.text_input(
                            f"Option {chr(65 + option_index)}",
                            value=(question.get("options") or ["", "", "", ""])[option_index],
                            key=f"{question_key}_option_{option_index}",
                        )
                        for option_index in range(4)
                    ]
                    correct_label = st.selectbox(
                        "Correct answer", ["A", "B", "C", "D"],
                        index=int(question.get("answer_index", 0)),
                        key=f"{question_key}_answer",
                    )
                    marks = st.number_input(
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
                        key=f"{question_key}_explanation",
                    )
                    reviewed_questions.append({
                        "type": "mcq", "question": question_text.strip(),
                        "options": [option.strip() for option in options],
                        "answer_index": "ABCD".index(correct_label),
                        "marks": marks, "negative_marks": negative_marks,
                        "explanation": explanation.strip(),
                    })
                else:
                    max_marks = st.number_input(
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

                order_col, delete_col, _ = st.columns([1, 1, 3])
                move_up = order_col.button("Move up", key=f"{question_key}_up", disabled=index == 0)
                delete_question = delete_col.button("Delete", key=f"{question_key}_delete")
                move_down = st.button(
                    "Move down", key=f"{question_key}_down",
                    disabled=index >= len(draft["questions"]) - 1,
                )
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
            st.session_state[draft_key] = draft
            st.rerun()
        st.session_state[draft_key] = draft
        add_mcq_col, add_theory_col = st.columns(2)
        if add_mcq_col.button("Add MCQ question", key=f"add_mcq_{draft_id}"):
            draft["questions"].append(_new_draft_question("mcq"))
            st.session_state[draft_key] = draft
            st.rerun()
        if add_theory_col.button("Add Theory question", key=f"add_theory_{draft_id}"):
            draft["questions"].append(_new_draft_question("theory"))
            st.session_state[draft_key] = draft
            st.rerun()
        local_start = datetime.combine(test_date, test_time, tzinfo=LOCAL_TIMEZONE)
        local_deadline = datetime.combine(deadline_date, deadline_time, tzinfo=LOCAL_TIMEZONE)
        duration_minutes = int(round(float(duration_hours) * 60))
        total_marks = sum(
            float(question.get("max_marks", 0))
            if question.get("type") == "theory" else float(question.get("marks", 0))
            for question in reviewed_questions
        )
        st.info(
            f"Scheduled for {local_start.strftime('%d %b %Y, %I:%M %p')} India time · "
            f"Duration: {duration_minutes / 60:g} hour(s) · "
            f"Deadline: {local_deadline.strftime('%A, %d %b %Y at %I:%M %p')} India time · "
            f"Total marks: {total_marks:g}."
        )
        show_mcq_correct_answers = st.checkbox(
            "Show correct MCQ answers to students after results are published",
            key=f"show_live_test_answers_{note['id']}_{draft_id}",
        )
        if st.button(
            "Publish live test to this course",
            type="primary",
            key=f"publish_live_test_{note['id']}_{draft_id}",
        ):
            if local_start <= datetime.now(LOCAL_TIMEZONE):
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
                        questions=reviewed_questions,
                        show_mcq_correct_answers=show_mcq_correct_answers,
                    )
                except (APIError, PermissionError, RuntimeError, ValueError) as error:
                    st.error(f"Could not publish the live test: {error}")
                else:
                    st.session_state.pop(draft_key, None)
                    st.success("Standalone live test published for this course." if note.get("_standalone_external") else "Live test published in this course.")
                    st.rerun()

    standalone = bool(note.get("_standalone_external"))
    st.markdown("#### Standalone tests for this course" if standalone else "#### Tests scheduled for this course note")
    try:
        tests = get_teacher_live_tests(
            None if standalone else str(note["id"]),
            subject_id=note["subject_id"] if standalone else None,
        )
    except (APIError, PermissionError, RuntimeError) as error:
        st.error(f"Could not load course live tests: {error}")
        return
    if not tests:
        st.info("No standalone tests have been scheduled for this course yet." if standalone else "No live tests have been scheduled for this note yet.")
        return
    for test in tests:
        start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
        start_local = start.astimezone(LOCAL_TIMEZONE)
        duration_minutes = int(test["duration_minutes"])
        deadline_local = live_test_deadline(test).astimezone(LOCAL_TIMEZONE)
        with st.expander(f"{test['title']} · {start_local.strftime('%d %b, %I:%M %p')}"):
            st.write(f"Topics: {', '.join(test.get('topics') or [])}")
            st.caption(
                f"Duration: {duration_minutes / 60:g} hour(s) · "
                f"Deadline: {deadline_local.strftime('%A, %d %b %Y at %I:%M %p')} India time"
            )
            try:
                attempts = get_teacher_live_test_attempts(test["id"])
            except (APIError, PermissionError, RuntimeError) as error:
                st.error(f"Could not load student attempts: {error}")
                continue
            if attempts:
                st.dataframe(
                    [
                        {
                            "Student": row.get("student_name", "Student"),
                            "Status": row["status"],
                            "Score": f"{row['score']}%" if row.get("score") is not None else row.get("grading_status", "—").replace("_", " ").title(),
                            "Started": row.get("started_at"),
                            "Finished": row.get("submitted_at"),
                            "Cancellation": row.get("cancel_reason"),
                        }
                        for row in attempts
                    ],
                    hide_index=True,
                    width="stretch",
                )
                render_teacher_live_test_review(
                    test, attempts, key_prefix=f"course_test_{test['id']}"
                )
            else:
                st.caption("No students have started this test yet.")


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


def _collect_answers(
    test_id: str, student_id: str, questions: list[dict],
    defaults: list[dict] | None = None,
) -> list[dict]:
    answers = []
    defaults = defaults or []
    for index, question in enumerate(questions):
        saved = defaults[index] if index < len(defaults) else {}
        saved_answer = saved.get("answer") if isinstance(saved, dict) else None
        value = st.session_state.get(
            f"live_answer_{test_id}_{student_id}_{index}", saved_answer
        )
        marked_for_review = bool(st.session_state.get(
            f"live_review_{test_id}_{student_id}_{index}",
            saved.get("marked_for_review", False) if isinstance(saved, dict) else False,
        ))
        if question.get("type", "mcq") == "theory":
            value = str(value or "")[:MAX_STUDENT_ANSWER_CHARS]
            word_limit = question.get("word_limit")
            if word_limit:
                value = " ".join(value.split()[:int(word_limit)])
        else:
            options = question.get("options", [])
            if isinstance(value, str) and value in options:
                value = options.index(value)
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < 4:
                value = None
        answers.append({"answer": value, "marked_for_review": marked_for_review})
    return answers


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


def _student_live_test_attempt(test: dict, student_id: int | str, attempt_session: dict) -> None:
    test_id = str(test["id"])
    student_key = str(student_id)
    session_key = f"live_test_attempt_{test_id}_{student_key}"
    finish_key = f"live_test_finish_{test_id}_{student_key}"
    grade_after_stop_key = f"live_test_grade_after_stop_{test_id}_{student_key}"
    questions = attempt_session["questions"]
    question_keys = [f"live_test_question_{test_id}_{student_key}_{index}" for index in range(len(questions))]
    event = _monitor(
        key=f"live_test_monitor_{test_id}_{student_key}",
        end_at=attempt_session["ends_at"],
        question_keys=[
            {"key": f"st-key-{question_keys[index]}", "type": question.get("type", "mcq"), "word_limit": question.get("word_limit")}
            for index, question in enumerate(questions)
        ],
        finish_test=bool(st.session_state.get(finish_key)),
        default={"state": "waiting", "reason": ""},
    )
    if not isinstance(event, dict):
        event = {"state": "waiting", "reason": ""}

    saved_key = f"live_test_last_saved_{test_id}_{student_key}"
    saved_answers = attempt_session.get("answers") or []
    st.session_state.setdefault(saved_key, saved_answers)
    if event.get("state") == "stopped" and st.session_state.get(finish_key):
        if st.session_state.get(grade_after_stop_key):
            with st.spinner("Your test is submitted. Gemini is checking written answers…"):
                try:
                    _grade_theory_answers(test_id, student_id, questions, attempt_session.get("answers") or [])
                except (APIError, PermissionError, RuntimeError, ValueError) as error:
                    st.warning(f"AI grading needs manual review: {error}")
        st.session_state.pop(session_key, None)
        st.session_state.pop(saved_key, None)
        st.session_state.pop(finish_key, None)
        st.session_state.pop(grade_after_stop_key, None)
        st.rerun()
        return
    if event.get("state") in {"cancelled", "expired"}:
        result_status = event["state"]
        answers = _collect_answers(test_id, student_key, questions, saved_answers)
        try:
            with st.spinner("Saving your answers and closing the test attempt…"):
                finish_live_test(
                    test_id,
                    student_id,
                    answers,
                    status=result_status,
                    cancel_reason=event.get("reason") if result_status == "cancelled" else None,
                )
        except (APIError, PermissionError, RuntimeError, ValueError) as error:
            st.error(f"Could not save the ended test: {error}")
            return
        st.session_state.pop(session_key, None)
        st.session_state.pop(saved_key, None)
        st.session_state.pop(finish_key, None)
        st.session_state.pop(grade_after_stop_key, None)
        st.rerun()
        return

    if event.get("state") not in {"active", "autosave"}:
        st.info(
            "Choose **Entire screen**, allow camera and microphone access, then click **Continue in full screen**. "
            "The questions open after the screen-share, camera, and voice checks pass. "
            "During the test, stay in camera view, face the screen, and do not open other websites "
            "or switch tabs or apps. Switching away, exiting full screen, or stopping sharing cancels immediately. "
            "Sustained looking away, speech, leaving camera view, or another person may trigger three warnings; "
            "a further disturbance cancels the test. Brief natural movement is okay, but sustained body movement can trigger a warning."
        )
        return

    answers = _collect_answers(test_id, student_key, questions, saved_answers)
    if event.get("state") == "autosave" and isinstance(event.get("answers"), list):
        component_answers = event["answers"]
        if component_answers != st.session_state.get(saved_key):
            answers = component_answers
    if answers != st.session_state.get(saved_key):
        try:
            save_live_test_progress(test_id, student_id, answers)
            st.session_state[saved_key] = answers
        except (APIError, PermissionError, RuntimeError, ValueError) as error:
            st.warning(f"Your latest answer could not be auto-saved: {error}")

    st.markdown(
        """<style>
        :root { color-scheme: light !important; background: #fff !important; }
        html, body, .stApp, [data-testid="stAppViewContainer"],
        [data-testid="stMain"], [data-testid="stMainBlockContainer"] {
            color-scheme: light !important;
            color: #172033 !important;
            background: #fff !important;
        }
        .st-key-live_test_fullscreen {
            position: fixed; inset: 0; z-index: 100000; box-sizing: border-box;
            overflow-y: auto; padding: clamp(20px, 4vh, 48px) clamp(16px, 8vw, 120px) 48px;
            background: #fff !important; color: #172033 !important;
            color-scheme: light !important;
            animation: none !important; transition: none !important;
        }
        .st-key-live_test_fullscreen > div { max-width: 1000px; margin: 0 auto; }
        .st-key-live_test_fullscreen, .st-key-live_test_fullscreen * {
            opacity: 1 !important; filter: none !important;
        }
        .st-key-live_test_fullscreen p, .st-key-live_test_fullscreen label,
        .st-key-live_test_fullscreen textarea,
        .st-key-live_test_fullscreen [data-testid="stMarkdownContainer"] {
            color: #172033 !important;
        }
        .st-key-live_test_fullscreen textarea { background: #fff !important; }
        #live-test-question-palette { display:flex; flex-wrap:wrap; gap:8px; margin:14px 0 20px; }
        #live-test-question-palette button { border:1px solid #c7d2dc; border-radius:999px; padding:7px 12px; background:#f1f5f9; cursor:pointer; }
        .live-test-word-counter { margin:4px 0 12px; font-size:12px; color:#52606d; text-align:right; }
        .live-test-word-counter.over-limit { color:#b42318; font-weight:700; }
        </style>""",
        unsafe_allow_html=True,
    )
    with st.container(key="live_test_fullscreen"):
        st.markdown(f"#### {escape(attempt_session['title'])}")
        st.caption("Use the question buttons to jump between questions. Mark any question you want to revisit.")
        palette_buttons = "".join(
            f"<button type='button' data-question-index='{index}' aria-label='Question {index + 1}, unanswered'>Q{index + 1}</button>"
            for index in range(len(questions))
        )
        st.markdown(f"<nav id='live-test-question-palette' aria-label='Question palette'>{palette_buttons}</nav>", unsafe_allow_html=True)
        for index, question in enumerate(questions):
            kind = question.get("type", "mcq")
            saved = saved_answers[index] if index < len(saved_answers) else {}
            saved_answer = saved.get("answer") if isinstance(saved, dict) else None
            saved_review = bool(saved.get("marked_for_review", False)) if isinstance(saved, dict) else False
            with st.container(key=question_keys[index], border=True):
                prompt_col, marks_col = st.columns([0.82, 0.18])
                prompt_col.markdown(f"**{index + 1}. {question['question']}**")
                maximum = float(question.get("max_marks", 5) if kind == "theory" else question.get("marks", 1))
                marks_col.markdown(
                    f"<div style='text-align:right'><strong>{maximum:g} "
                    f"{'mark' if maximum == 1 else 'marks'}</strong></div>", unsafe_allow_html=True,
                )
                if kind == "mcq":
                    selected_index = saved_answer if isinstance(saved_answer, int) else None
                    if isinstance(saved_answer, str) and saved_answer in question.get("options", []):
                        selected_index = question["options"].index(saved_answer)
                    st.radio(
                        "Choose one answer", question["options"], index=selected_index,
                        key=f"live_answer_{test_id}_{student_key}_{index}",
                        label_visibility="collapsed",
                    )
                else:
                    initial_text = str(saved_answer or "")
                    st.text_area(
                        "Write your answer", value=initial_text, height=240,
                        key=f"live_answer_{test_id}_{student_key}_{index}",
                        placeholder="Write your answer here…",
                    )
                    limit = question.get("word_limit")
                    initial_count = len(initial_text.split())
                    limit_text = f" / {int(limit)} words" if limit else " words"
                    st.markdown(
                        f"<div class='live-test-word-counter' data-question-index='{index}' "
                        f"data-word-limit='{int(limit or 0)}'>Word count: {initial_count}{limit_text}</div>",
                        unsafe_allow_html=True,
                    )
                st.checkbox(
                    "Mark for review", value=saved_review,
                    key=f"live_review_{test_id}_{student_key}_{index}",
                )
        if st.button("Submit test", type="primary", key=f"submit_live_test_{test_id}_{student_key}"):
            final_answers = _collect_answers(test_id, student_key, questions, saved_answers)
            try:
                with st.spinner("Saving your answers and submitting the test…"):
                    finished_attempt = finish_live_test(test_id, student_id, final_answers)
            except (APIError, PermissionError, RuntimeError, ValueError) as error:
                st.error(f"Could not submit the test: {error}")
                return
            if finished_attempt.get("status") != "submitted":
                st.session_state.pop(session_key, None)
                st.session_state.pop(saved_key, None)
                st.session_state.pop(finish_key, None)
                st.session_state.pop(grade_after_stop_key, None)
                st.rerun()
                return
            theory_questions = [
                (index, question, final_answers[index])
                for index, question in enumerate(questions)
                if question.get("type") == "theory" and str(final_answers[index].get("answer") or "").strip()
            ]
            # Keep the exam component mounted for one final render so it can
            # stop devices, remove the timer pill, and exit fullscreen first.
            attempt_session["answers"] = final_answers
            st.session_state[session_key] = attempt_session
            st.session_state[finish_key] = True
            st.session_state[grade_after_stop_key] = bool(theory_questions)
            st.rerun()



def _active_live_test_ids(student_id: int | str) -> set[str]:
    prefix = "live_test_attempt_"
    suffix = f"_{student_id}"
    return {
        key[len(prefix):-len(suffix)]
        for key in st.session_state
        if key.startswith(prefix) and key.endswith(suffix) and len(key) > len(prefix) + len(suffix)
    }


def _student_live_test_tab(note: dict) -> None:
    student = st.session_state.get("student_data") or {}
    student_id = student.get("student_id")
    if student_id is None:
        st.error("Log in as a student to access course live tests.")
        return
    try:
        tests = get_student_live_tests(
            str(note["id"]), note["subject_id"], student_id,
            active_attempt_ids=_active_live_test_ids(student_id),
        )
    except (APIError, PermissionError, RuntimeError, ValueError) as error:
        st.error(f"Could not load live tests for this course: {error}")
        return
    if not tests:
        st.info("There are no live tests scheduled for this course note.")
        return

    _render_student_live_test_cards(note, tests, student_id)


def _render_student_live_test_cards(note: dict, tests: list[dict], student_id: int | str) -> None:

    for test in tests:
        attempt = test.get("attempt") or {}
        start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
        start_local = start.astimezone(LOCAL_TIMEZONE)
        duration_minutes = int(test["duration_minutes"])
        deadline_local = datetime.fromisoformat(test["ends_at"].replace("Z", "+00:00")).astimezone(LOCAL_TIMEZONE)
        with st.container(border=True):
            st.markdown(f"### {escape(test['title'])}")
            st.write(f"Topics: {', '.join(test.get('topics') or [])}")
            st.caption(
                f"Starts {start_local.strftime('%A, %d %b %Y at %I:%M %p')} India time · "
                f"Duration {duration_minutes / 60:g} hour(s) · "
                f"Deadline {deadline_local.strftime('%A, %d %b %Y at %I:%M %p')} India time"
            )
            session_key = f"live_test_attempt_{test['id']}_{student_id}"
            active_session = st.session_state.get(session_key)
            if active_session:
                _student_live_test_attempt(test, student_id, active_session)
                continue
            if test.get("availability") == "open" and not attempt:
                notification_key = f"live_test_started_toast_{test['id']}_{student_id}"
                if not st.session_state.get(notification_key):
                    st.toast(f"{test['title']} has started. You can take it now.", icon="🔔")
                    st.session_state[notification_key] = True
            if attempt.get("status") == "submitted":
                if attempt.get("results_published"):
                    _render_student_test_results(test, attempt)
                else:
                    status = (attempt.get("grading_status") or "").replace("_", " ").title()
                    if status in {"Checking", "Pending Manual Review"}:
                        st.info(f"Test submitted. Results are being checked: {status}.")
                    else:
                        st.success("Test submitted. Your teacher is reviewing and will publish the results.")
            elif attempt.get("status") == "cancelled":
                st.error(f"Attempt cancelled: {attempt.get('cancel_reason') or 'monitoring detected an interruption'}.")
            elif attempt.get("status") == "expired":
                st.warning("This test attempt expired. Answers cannot be submitted after the test timer or teacher-set deadline.")
            elif test["availability"] == "upcoming":
                st.info("This live test is not open yet.")
            elif test["availability"] == "closed":
                st.warning("You missed this test. The submission deadline has passed; starting and submitting are closed.")
            else:
                attempt_text = "Resume test" if attempt.get("status") == "in_progress" else "Start live test"
                st.info(
                    "**Before starting:** Choose **Entire screen**, allow camera and microphone access, "
                    "then click **Continue in full screen**. The questions open after the screen-share, "
                    "camera, and voice checks pass.\n\n"
                    "**During the test:** Stay in camera view, face the screen, and do not open other "
                    "websites or switch tabs or apps. Switching away, exiting full screen, or stopping screen sharing cancels "
                    "immediately. Sustained looking away, speech, leaving camera view, or another person "
                    "can trigger three warnings; a further disturbance cancels the test. Brief natural "
                    "movement is okay, but sustained body movement can trigger a warning."
                )
                acknowledge = st.checkbox(
                    "I have read and understand the live-test instructions.",
                    key=f"live_test_ack_{test['id']}_{student_id}",
                )
                if st.button(
                    attempt_text,
                    type="primary",
                    key=f"begin_live_test_{test['id']}_{student_id}",
                    disabled=not acknowledge,
                ):
                    try:
                        with st.spinner("Starting your attempt and loading the test…"):
                            session = begin_live_test(test["id"], student_id)
                    except (APIError, PermissionError, RuntimeError, ValueError) as error:
                        st.error(f"Could not start the test: {error}")
                    else:
                        st.session_state[session_key] = {
                            "attempt_id": session["attempt"]["id"],
                            "questions": session["questions"],
                            "answers": session.get("answers", []),
                            "ends_at": session["ends_at"],
                            "title": session["title"],
                            "topics": session["topics"],
                        }
                        st.rerun()


def _render_student_live_tests_body(notes: list[dict]) -> None:
    student = st.session_state.get("student_data") or {}
    student_id = student.get("student_id")
    st.markdown("### Live Tests")
    st.caption(
        "Find tests scheduled for your enrolled courses here. Tests open at the "
        "listed start time and must be completed within the stated duration. "
        "Submitted multiple-choice tests are marked automatically, and your score "
        "is shared with your teacher."
    )
    if student_id is None:
        st.error("Log in as a student to access course live tests.")
        return
    scheduled_notes = []
    for note in notes:
        try:
            tests = get_student_live_tests(
                str(note["id"]), note["subject_id"], student_id,
                active_attempt_ids=_active_live_test_ids(student_id),
            )
        except (APIError, PermissionError, RuntimeError, ValueError) as error:
            st.error(f"Could not load live tests for {note.get('title', 'a course note')}: {error}")
            return
        if tests:
            scheduled_notes.append((note, tests))

    scheduled_groups = [
        (
            f"{note.get('subject_name', 'Course')} · {note.get('title', 'Course note')}",
            note,
            tests,
        )
        for note, tests in scheduled_notes
    ]
    try:
        subjects = get_student_live_test_subjects(student_id)
    except (APIError, PermissionError, RuntimeError, ValueError) as error:
        st.error(f"Could not load your course tests: {error}")
        return
    for subject in subjects:
        try:
            tests = get_student_live_tests(
                None, subject["subject_id"], student_id,
                active_attempt_ids=_active_live_test_ids(student_id),
            )
        except (APIError, PermissionError, RuntimeError, ValueError) as error:
            st.error(f"Could not load standalone tests for {subject['subject_name']}: {error}")
            return
        if tests:
            standalone_note = {
                "subject_name": subject["subject_name"],
                "title": "Tests from external material",
            }
            scheduled_groups.append((
                f"{subject['subject_name']} · Standalone tests",
                standalone_note,
                tests,
            ))

    if not scheduled_groups:
        st.info("No live tests have been scheduled for your enrolled courses yet.")
        return

    for group_label, note, tests in scheduled_groups:
        has_active_attempt = any(
            (test.get("attempt") or {}).get("status") == "in_progress"
            for test in tests
        )
        with st.expander(
            group_label,
            expanded=len(scheduled_groups) == 1 or has_active_attempt,
        ):
            _render_student_live_test_cards(note, tests, student_id)


@st.fragment(run_every="15s")
def _render_student_live_tests_with_refresh(notes: list[dict]) -> None:
    _render_student_live_tests_body(notes)


@st.fragment
def _render_student_live_tests_without_refresh(notes: list[dict]) -> None:
    _render_student_live_tests_body(notes)


def render_student_live_tests(notes: list[dict]) -> None:
    student = st.session_state.get("student_data") or {}
    student_id = student.get("student_id")
    if student_id is not None and _active_live_test_ids(student_id):
        # A timed rerun while answering can dim the page and interrupt entry.
        _render_student_live_tests_without_refresh(notes)
    else:
        _render_student_live_tests_with_refresh(notes)


def render_live_test_tab(note: dict, note_text: str = "") -> None:
    st.markdown("### Live Tests")
    st.caption(
        "Live tests are separate from regular assessments. Submitted multiple-choice "
        "tests are marked automatically, and the score is shared with your teacher."
    )
    if st.session_state.get("teacher_data"):
        _teacher_live_test_tab(note, note_text)
    elif st.session_state.get("student_data"):
        _student_live_test_tab(note)
    else:
        st.info("Log in as a teacher or student to access course live tests.")
