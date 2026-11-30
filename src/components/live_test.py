from datetime import datetime, time, timedelta
from html import escape
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import streamlit as st
import streamlit.components.v1 as components
from google.genai import errors
from postgrest.exceptions import APIError

from src.ai.live_test_generator import generate_live_test_questions
from src.database.live_tests_db import (
    begin_live_test,
    create_live_test,
    finish_live_test,
    get_student_live_tests,
    get_teacher_live_test_attempts,
    get_teacher_live_tests,
)


LOCAL_TIMEZONE = ZoneInfo("Asia/Kolkata")
_monitor = components.declare_component(
    "course_live_test_monitor",
    path=str(Path(__file__).resolve().parent / "live_test_monitor"),
)


def _teacher_live_test_tab(note: dict, note_text: str) -> None:
    teacher = st.session_state.get("teacher_data") or {}
    teacher_id = teacher.get("teacher_id") or teacher.get("id")
    if teacher_id is None or str(note.get("teacher_id")) != str(teacher_id):
        st.error("Log in as this course's teacher to schedule a live test.")
        return

    st.markdown("#### Schedule an AI-generated course test")
    st.caption(
        "AI creates multiple-choice questions from the course note and selected topics. "
        "Review and edit each question, answer key, and point value before publishing."
    )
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
            "Number of questions", min_value=3, max_value=30, value=10,
            step=1, key=f"live_test_count_{note['id']}"
        )

    topics = [
        topic.strip()
        for topic in topics_text.replace("\n", ",").split(",")
        if topic.strip()
    ]
    draft_key = f"live_test_draft_{note['id']}"
    if st.button(
        "Generate test questions with AI",
        type="primary",
        key=f"generate_live_test_{note['id']}",
        disabled=not title.strip() or not topics,
    ):
        try:
            with st.spinner("Creating and checking the test questions…"):
                questions = generate_live_test_questions(
                    note_text=note_text,
                    topics=topics,
                    question_count=int(question_count),
                )
        except (RuntimeError, ValueError, errors.APIError) as error:
            st.error(f"Could not generate the test: {error}")
        else:
            st.session_state[draft_key] = {
                "draft_id": uuid4().hex[:10],
                "title": title.strip(),
                "topics": topics,
                "questions": questions,
            }

    draft = st.session_state.get(draft_key)
    if draft:
        st.markdown("#### Review the generated questions")
        st.caption(
            f"{len(draft['questions'])} multiple-choice questions · "
            f"{', '.join(draft['topics'])}"
        )
        draft_id = draft["draft_id"]
        reviewed_questions = []
        for index, question in enumerate(draft["questions"]):
            with st.expander(f"Question {index + 1}", expanded=index == 0):
                question_key = f"live_test_q_{note['id']}_{draft_id}_{index}"
                question_text = st.text_area(
                    "Question", value=question["question"], key=f"{question_key}_text"
                )
                options = [
                    st.text_input(
                        f"Option {chr(65 + option_index)}",
                        value=question["options"][option_index],
                        key=f"{question_key}_option_{option_index}",
                    )
                    for option_index in range(4)
                ]
                correct_label = st.selectbox(
                    "Correct answer",
                    ["A", "B", "C", "D"],
                    index=int(question["answer_index"]),
                    key=f"{question_key}_answer",
                )
                explanation = st.text_area(
                    "Teacher explanation",
                    value=question.get("explanation", ""),
                    key=f"{question_key}_explanation",
                )
                points = st.number_input(
                    "Marks for this question",
                    min_value=0.5,
                    max_value=100.0,
                    value=float(question.get("points", 1)),
                    step=0.5,
                    key=f"{question_key}_points",
                )
                reviewed_questions.append({
                    "question": question_text.strip(),
                    "options": [option.strip() for option in options],
                    "answer_index": "ABCD".index(correct_label),
                    "explanation": explanation.strip(),
                    "points": points,
                })

        local_start = datetime.combine(test_date, test_time, tzinfo=LOCAL_TIMEZONE)
        duration_minutes = int(round(float(duration_hours) * 60))
        st.info(
            f"Scheduled for {local_start.strftime('%d %b %Y, %I:%M %p')} India time · "
            f"Duration: {duration_minutes / 60:g} hour(s)."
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
            elif any(
                not question["question"]
                or any(not option for option in question["options"])
                for question in reviewed_questions
            ):
                st.error("Complete every question and answer option before publishing.")
            else:
                try:
                    create_live_test(
                        note=note,
                        title=draft["title"],
                        topics=draft["topics"],
                        scheduled_start=local_start,
                        duration_minutes=duration_minutes,
                        questions=reviewed_questions,
                    )
                except (APIError, PermissionError, RuntimeError, ValueError) as error:
                    st.error(f"Could not publish the live test: {error}")
                else:
                    st.session_state.pop(draft_key, None)
                    st.success("Live test published in this course.")
                    st.rerun()

    st.markdown("#### Tests scheduled for this course note")
    try:
        tests = get_teacher_live_tests(str(note["id"]))
    except (APIError, PermissionError, RuntimeError) as error:
        st.error(f"Could not load course live tests: {error}")
        return
    if not tests:
        st.info("No live tests have been scheduled for this note yet.")
        return
    for test in tests:
        start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
        start_local = start.astimezone(LOCAL_TIMEZONE)
        duration_minutes = int(test["duration_minutes"])
        deadline_local = start_local + timedelta(minutes=duration_minutes)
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
                            "Score": (
                                f"{row['points_earned']:g} / {row['points_total']:g} marks "
                                f"({row['score']}%)"
                                if row.get("score") is not None else None
                            ),
                            "Started": row.get("started_at"),
                            "Finished": row.get("submitted_at"),
                            "Cancellation": row.get("cancel_reason"),
                        }
                        for row in attempts
                    ],
                    hide_index=True,
                    width="stretch",
                )
            else:
                st.caption("No students have started this test yet.")


def _collect_answers(test_id: str, student_id: str, questions: list[dict]) -> list[int | None]:
    answers = []
    for index, question in enumerate(questions):
        value = st.session_state.get(f"live_answer_{test_id}_{student_id}_{index}")
        if isinstance(value, int) and not isinstance(value, bool):
            answers.append(value)
        elif isinstance(value, str) and value in question["options"]:
            answers.append(question["options"].index(value))
        else:
            answers.append(None)
    return answers


def _student_live_test_attempt(test: dict, student_id: int | str, attempt_session: dict) -> None:
    test_id = str(test["id"])
    student_key = str(student_id)
    session_key = f"live_test_attempt_{test_id}_{student_key}"
    end_at = attempt_session["ends_at"]
    event = _monitor(
        key=f"live_test_monitor_{test_id}_{student_key}",
        end_at=end_at,
        default={"state": "waiting", "reason": ""},
    )
    if not isinstance(event, dict):
        event = {"state": "waiting", "reason": ""}

    if event.get("state") in {"cancelled", "expired"}:
        result_status = event["state"]
        try:
            result = finish_live_test(
                test_id,
                student_id,
                _collect_answers(test_id, student_key, attempt_session["questions"]),
                status=result_status,
                cancel_reason=event.get("reason") if result_status == "cancelled" else None,
            )
        except (APIError, PermissionError, RuntimeError, ValueError) as error:
            st.error(f"Could not save the ended test: {error}")
            return
        st.session_state.pop(session_key, None)
        st.rerun()
        return

    if event.get("state") != "active":
        st.info(
            "Allow camera and microphone access, choose **Entire screen**, and keep the test in full screen. "
            "The questions open automatically after screen sharing, camera, and voice checks are ready. "
            "During the test, stay in camera view, face the screen, and do not open other websites "
            "or switch tabs or apps. "
            "Switching away, exiting full screen, or stopping screen sharing cancels immediately. "
            "Sustained looking away, speech, leaving camera view, or another person can trigger three warnings; "
            "a further disturbance cancels the test. Small natural movements are okay."
        )
        return

    st.markdown(
        """<style>
        .st-key-live_test_fullscreen {
            position: fixed;
            inset: 0;
            z-index: 100000;
            box-sizing: border-box;
            overflow-y: auto;
            padding: clamp(20px, 4vh, 48px) clamp(16px, 8vw, 120px) 48px;
            background: #fff;
        }
        .st-key-live_test_fullscreen > div {
            max-width: 1000px;
            margin: 0 auto;
        }
        </style>""",
        unsafe_allow_html=True,
    )
    with st.container(key="live_test_fullscreen"):
        st.markdown(f"#### {escape(attempt_session['title'])}")
        st.caption(f"Topics: {', '.join(attempt_session.get('topics', []))}")
        with st.form(f"submit_live_test_{test_id}_{student_key}"):
            for index, question in enumerate(attempt_session["questions"]):
                with st.container(border=True):
                    prompt_col, points_col = st.columns([0.82, 0.18])
                    prompt_col.markdown(f"**{index + 1}. {question['question']}**")
                    points = float(question.get("points", 1))
                    points_col.markdown(
                        f"<div style='text-align:right'><strong>{points:g} "
                        f"{'mark' if points == 1 else 'marks'}</strong></div>",
                        unsafe_allow_html=True,
                    )
                    st.radio(
                        "Choose one answer",
                        question["options"],
                        index=None,
                        key=f"live_answer_{test_id}_{student_key}_{index}",
                        label_visibility="collapsed",
                    )
            submit = st.form_submit_button("Submit live test", type="primary")
    if submit:
        try:
            result = finish_live_test(
                test_id,
                student_id,
                _collect_answers(test_id, student_key, attempt_session["questions"]),
            )
        except (APIError, PermissionError, RuntimeError, ValueError) as error:
            st.error(f"Could not submit the test: {error}")
            return
        st.session_state.pop(session_key, None)
        st.rerun()


def _student_live_test_tab(note: dict) -> None:
    student = st.session_state.get("student_data") or {}
    student_id = student.get("student_id")
    if student_id is None:
        st.error("Log in as a student to access course live tests.")
        return
    try:
        tests = get_student_live_tests(str(note["id"]), note["subject_id"], student_id)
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
        deadline_local = start_local + timedelta(minutes=duration_minutes)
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
            if attempt.get("status") == "submitted":
                st.success(f"Submitted. Score: {attempt.get('score')}%.")
            elif attempt.get("status") == "cancelled":
                st.error(f"Attempt cancelled: {attempt.get('cancel_reason') or 'monitoring detected an interruption'}.")
            elif attempt.get("status") == "expired":
                st.warning("This test attempt expired.")
            elif test["availability"] == "upcoming":
                st.info("This live test is not open yet.")
            elif test["availability"] == "closed":
                st.warning("The scheduled test window has ended.")
            else:
                attempt_text = "Resume test" if attempt.get("status") == "in_progress" else "Start live test"
                st.info(
                    "**Before starting:** Allow camera and microphone access, choose **Entire screen**, "
                    "and keep the test in full screen. The questions open automatically after the "
                    "screen-share, camera, and voice checks are ready.\n\n"
                    "**During the test:** Stay in camera view, face the screen, and do not open other "
                    "websites or switch tabs or apps. Switching away, exiting full screen, or stopping screen sharing cancels "
                    "immediately. Sustained looking away, speech, leaving camera view, or another person "
                    "can trigger three warnings; a further disturbance cancels the test. Small natural "
                    "movements are okay."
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
                        session = begin_live_test(test["id"], student_id)
                    except (APIError, PermissionError, RuntimeError, ValueError) as error:
                        st.error(f"Could not start the test: {error}")
                    else:
                        st.session_state[session_key] = {
                            "attempt_id": session["attempt"]["id"],
                            "questions": session["questions"],
                            "ends_at": session["ends_at"],
                            "title": session["title"],
                            "topics": session["topics"],
                        }
                        st.rerun()


def render_student_live_tests(notes: list[dict]) -> None:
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
    if not notes:
        st.info("No course notes are available for your enrolled subjects yet.")
        return

    scheduled_notes = []
    for note in notes:
        try:
            tests = get_student_live_tests(str(note["id"]), note["subject_id"], student_id)
        except (APIError, PermissionError, RuntimeError, ValueError) as error:
            st.error(f"Could not load live tests for {note.get('title', 'a course note')}: {error}")
            return
        if tests:
            scheduled_notes.append((note, tests))

    if not scheduled_notes:
        st.info("No live tests have been scheduled for your enrolled courses yet.")
        return

    for note, tests in scheduled_notes:
        has_active_attempt = any(
            (test.get("attempt") or {}).get("status") == "in_progress"
            for test in tests
        )
        with st.expander(
            f"{note.get('subject_name', 'Course')} · {note.get('title', 'Course note')}",
            expanded=len(scheduled_notes) == 1 or has_active_attempt,
        ):
            _render_student_live_test_cards(note, tests, student_id)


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
