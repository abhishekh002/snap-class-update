from datetime import datetime, timedelta, timezone

import streamlit as st

from src.database.config import get_supabase_admin_client


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _teacher_id() -> str:
    teacher = st.session_state.get("teacher_data") or {}
    teacher_id = teacher.get("teacher_id") or teacher.get("id")
    if teacher_id is None:
        raise PermissionError("Log in as a teacher to manage live tests.")
    return str(teacher_id)


def _student_id(student_id: int | str) -> str:
    student = st.session_state.get("student_data") or {}
    if student.get("student_id") is None or str(student.get("student_id")) != str(student_id):
        raise PermissionError("Log in as the student to access this live test.")
    return str(student_id)


def _student_enrolled(client, student_id: str, subject_id: str) -> bool:
    response = (
        client.table("subject_students")
        .select("student_id")
        .eq("student_id", student_id)
        .eq("subject_id", subject_id)
        .limit(1)
        .execute()
    )
    return bool(response.data)


def _get_test(test_id: str, client=None) -> dict:
    admin = client or get_supabase_admin_client()
    response = admin.table("course_live_tests").select("*").eq("id", test_id).limit(1).execute()
    if not response.data:
        raise ValueError("This live test is no longer available.")
    return response.data[0]


def _question_points(question: dict) -> float:
    points = question.get("points", 1)
    if isinstance(points, bool) or not isinstance(points, (int, float)) or not (0.5 <= points <= 100):
        raise ValueError("Each live-test question must be worth between 0.5 and 100 marks.")
    return float(points)


def create_live_test(
    *, note: dict, title: str, topics: list[str], scheduled_start: datetime,
    duration_minutes: int, questions: list[dict]
) -> dict:
    teacher_id = _teacher_id()
    if str(note.get("teacher_id")) != teacher_id:
        raise PermissionError("You can only create live tests in your own courses.")
    if not title.strip() or not topics or len(questions) < 3:
        raise ValueError("Add a title, topics, and at least three test questions.")
    if not 5 <= duration_minutes <= 480:
        raise ValueError("The test duration must be between 5 minutes and 8 hours.")
    for question in questions:
        _question_points(question)
    if scheduled_start.tzinfo is None:
        raise ValueError("Choose a date and time for the test.")
    if scheduled_start.astimezone(timezone.utc) <= _now():
        raise ValueError("Choose a test start time in the future.")

    client = get_supabase_admin_client()
    owned_subject = (
        client.table("subjects")
        .select("subject_id")
        .eq("subject_id", note["subject_id"])
        .eq("teacher_id", teacher_id)
        .limit(1)
        .execute()
    )
    if not owned_subject.data:
        raise PermissionError("You can only publish live tests for your own courses.")
    payload = {
        "note_id": str(note["id"]),
        "subject_id": str(note["subject_id"]),
        "teacher_id": teacher_id,
        "title": title.strip(),
        "topics": [topic.strip() for topic in topics if topic.strip()],
        "scheduled_start": scheduled_start.astimezone(timezone.utc).isoformat(),
        "duration_minutes": duration_minutes,
        "questions": questions,
    }
    response = client.table("course_live_tests").insert(payload).execute()
    if not response.data:
        raise RuntimeError("The live test was not published.")
    return response.data[0]


def get_teacher_live_tests(note_id: str) -> list[dict]:
    teacher_id = _teacher_id()
    client = get_supabase_admin_client()
    response = (
        client.table("course_live_tests")
        .select("id,note_id,subject_id,teacher_id,title,topics,scheduled_start,duration_minutes,created_at")
        .eq("note_id", str(note_id))
        .eq("teacher_id", teacher_id)
        .order("scheduled_start")
        .execute()
    )
    return response.data or []


def get_teacher_live_test_attempts(test_id: str) -> list[dict]:
    teacher_id = _teacher_id()
    client = get_supabase_admin_client()
    test = _get_test(test_id, client)
    if str(test["teacher_id"]) != teacher_id:
        raise PermissionError("You can only view results for your own live tests.")
    response = (
        client.table("course_live_test_attempts")
        .select("id,student_id,status,started_at,submitted_at,score,answers,cancel_reason")
        .eq("test_id", test_id)
        .order("started_at")
        .execute()
    )
    attempts = response.data or []
    questions = test.get("questions", [])
    total_points = sum(_question_points(question) for question in questions)
    for attempt in attempts:
        attempt["points_total"] = total_points
        attempt["points_earned"] = sum(
            _question_points(question)
            for index, question in enumerate(questions)
            if index < len(attempt.get("answers") or [])
            and attempt["answers"][index] == question.get("answer_index")
        )
    ids = [attempt["student_id"] for attempt in attempts]
    if ids:
        students = (
            client.table("students")
            .select("student_id,name")
            .in_("student_id", ids)
            .execute()
        ).data or []
        names = {str(row["student_id"]): row.get("name", "Student") for row in students}
        for attempt in attempts:
            attempt["student_name"] = names.get(str(attempt["student_id"]), "Student")
    return attempts


def get_student_live_tests(note_id: str, subject_id: int | str, student_id: int | str) -> list[dict]:
    student_id = _student_id(student_id)
    client = get_supabase_admin_client()
    if not _student_enrolled(client, student_id, str(subject_id)):
        return []
    response = (
        client.table("course_live_tests")
        .select("id,note_id,subject_id,title,topics,scheduled_start,duration_minutes")
        .eq("note_id", str(note_id))
        .eq("subject_id", str(subject_id))
        .order("scheduled_start")
        .execute()
    )
    tests = response.data or []
    if not tests:
        return []
    attempts = (
        client.table("course_live_test_attempts")
        .select("test_id,status,started_at,submitted_at,score,cancel_reason")
        .eq("student_id", student_id)
        .in_("test_id", [test["id"] for test in tests])
        .execute()
    ).data or []
    attempts_by_test = {attempt["test_id"]: attempt for attempt in attempts}
    now = _now()
    for test in tests:
        start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
        test["ends_at"] = (start + timedelta(minutes=int(test["duration_minutes"]))).isoformat()
        attempt = attempts_by_test.get(test["id"])
        if attempt and attempt["status"] == "in_progress" and now >= start + timedelta(minutes=int(test["duration_minutes"])):
            expired = (
                client.table("course_live_test_attempts")
                .update({"status": "expired", "submitted_at": now.isoformat()})
                .eq("test_id", test["id"])
                .eq("student_id", student_id)
                .eq("status", "in_progress")
                .select("test_id,status,started_at,submitted_at,score,cancel_reason")
                .execute()
            )
            attempt = expired.data[0] if expired.data else attempt
        test["attempt"] = attempt
        test["availability"] = (
            "upcoming" if now < start else
            "closed" if now >= start + timedelta(minutes=int(test["duration_minutes"])) else
            "open"
        )
    return tests


def begin_live_test(test_id: str, student_id: int | str) -> dict:
    student_id = _student_id(student_id)
    client = get_supabase_admin_client()
    test = _get_test(test_id, client)
    if not _student_enrolled(client, student_id, str(test["subject_id"])):
        raise PermissionError("You are not enrolled in this course.")
    start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
    end = start + timedelta(minutes=int(test["duration_minutes"]))
    now = _now()
    if now < start:
        raise ValueError("This live test has not started yet.")
    if now >= end:
        raise ValueError("The scheduled time for this live test has ended.")

    response = (
        client.table("course_live_test_attempts")
        .select("*")
        .eq("test_id", test_id)
        .eq("student_id", student_id)
        .limit(1)
        .execute()
    )
    attempt = response.data[0] if response.data else None
    if attempt and attempt["status"] != "in_progress":
        raise ValueError(f"This attempt is already {attempt['status']}.")
    if not attempt:
        created = client.table("course_live_test_attempts").insert({
            "test_id": test_id,
            "student_id": student_id,
            "status": "in_progress",
            "started_at": now.isoformat(),
        }).execute()
        if not created.data:
            raise RuntimeError("Your live test attempt could not be started.")
        attempt = created.data[0]

    safe_questions = [
        {
            "question": item["question"],
            "options": item["options"],
            "points": item.get("points", 1),
        }
        for item in test.get("questions", [])
    ]
    return {
        "attempt": attempt,
        "questions": safe_questions,
        "ends_at": end.isoformat(),
        "title": test["title"],
        "topics": test.get("topics", []),
    }


def finish_live_test(
    test_id: str, student_id: int | str, answers: list[int | None],
    *, status: str = "submitted", cancel_reason: str | None = None
) -> dict:
    student_id = _student_id(student_id)
    if status not in {"submitted", "cancelled", "expired"}:
        raise ValueError("Invalid live test result status.")
    client = get_supabase_admin_client()
    test = _get_test(test_id, client)
    if not _student_enrolled(client, student_id, str(test["subject_id"])):
        raise PermissionError("You are not enrolled in this course.")
    attempt_response = (
        client.table("course_live_test_attempts")
        .select("*")
        .eq("test_id", test_id)
        .eq("student_id", student_id)
        .limit(1)
        .execute()
    )
    if not attempt_response.data:
        raise ValueError("Start the live test before submitting it.")
    attempt = attempt_response.data[0]
    if attempt["status"] != "in_progress":
        return attempt

    start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
    end = start + timedelta(minutes=int(test["duration_minutes"]))
    now = _now()
    if status == "expired" and now < end:
        raise ValueError("The test timer has not ended yet.")
    final_status = "expired" if now >= end and status == "submitted" else status
    questions = test.get("questions", [])
    clean_answers = []
    points_earned = 0.0
    total_points = sum(_question_points(question) for question in questions)
    for index, question in enumerate(questions):
        answer = answers[index] if index < len(answers) else None
        if not isinstance(answer, int) or isinstance(answer, bool) or not 0 <= answer < 4:
            answer = None
        clean_answers.append(answer)
        if answer == question.get("answer_index"):
            points_earned += _question_points(question)
    score = round(100 * points_earned / total_points, 2) if total_points and final_status == "submitted" else None
    payload = {
        "status": final_status,
        "submitted_at": now.isoformat(),
        "answers": clean_answers,
        "score": score,
        "cancel_reason": (cancel_reason or "")[:500] or None,
    }
    updated = (
        client.table("course_live_test_attempts")
        .update(payload)
        .eq("id", attempt["id"])
        .eq("status", "in_progress")
        .select("*")
        .execute()
    )
    if not updated.data:
        raise RuntimeError("Your live test result could not be saved.")
    return updated.data[0]
