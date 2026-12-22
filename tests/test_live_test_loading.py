"""Offline checks for batched schedules and teacher-only review details."""

from datetime import datetime, timezone
import importlib
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch


class LiveTestLoadingTests(TestCase):
    @classmethod
    def setUpClass(cls):
        config = SimpleNamespace(get_supabase_admin_client=Mock())
        cls.enterClassContext(patch.dict(sys.modules, {"src.database.config": config}))
        cls.db = importlib.import_module("src.database.live_tests_db")

    def setUp(self):
        self.session = {"student_data": {"student_id": 7}}
        self.enterContext(patch.object(self.db.st, "session_state", self.session))
        self.enterContext(patch.object(self.db, "_now", return_value=datetime(2031, 4, 2, tzinfo=timezone.utc)))
        self.client = self.enterContext(patch.object(self.db, "get_supabase_admin_client")).return_value
        self.queries = []

    def rows(self, table, *pages):
        query = Mock()
        for method in ("select", "eq", "order", "range", "limit", "in_", "is_", "update"):
            getattr(query, method).return_value = query
        query.execute.side_effect = [SimpleNamespace(data=page) for page in pages]
        self.queries.append((table, query))
        return query

    def execute(self, fn, *args):
        self.client.table.side_effect = [query for _, query in self.queries]
        result = fn(*args)
        self.assertEqual([c.args[0] for c in self.client.table.call_args_list], [t for t, _ in self.queries])
        return result

    def schedule(self, count=1):
        self.rows("subject_students", [{"subject_id": 8, "subjects": {"name": "Math"}}])
        tests = [
            dict(id=str(i), subject_id=8, note_id=str(i) if i else None,
                 scheduled_start="2031-04-01T23:55:00Z", duration_minutes=30)
            for i in range(count)
        ]
        listing = self.rows("course_live_tests", tests)
        if count > 1:
            self.rows("course_notes", [
                dict(id=str(i), title=f"Note {i}", subject_id=8) for i in range(1, count)
            ])
        return listing

    def test_schedule_batches_note_and_standalone_tests(self):
        schedule = self.schedule(40)
        attempts = self.rows("course_live_test_attempts", [
            dict(test_id="3", status="submitted", score=81, answers=["private"], final_marks=[1])
        ])
        groups = self.execute(self.db.get_student_live_test_groups, 7)
        self.assertEqual(len(groups), 40)
        self.assertEqual(groups[-1][0], "Math · Standalone tests")
        schedule.in_.assert_called_once_with("subject_id", ["8"])
        attempts.eq.assert_called_once_with("student_id", "7")
        self.assertNotIn("questions", schedule.select.call_args.args[0])
        by_id = {test["id"]: test for _, tests in groups for test in tests}
        self.assertIsNone(by_id["3"]["attempt"]["score"])
        self.assertNotIn("answers", by_id["3"]["attempt"])
        self.assertNotIn("final_marks", by_id["3"]["attempt"])
        self.assertEqual(by_id["0"]["availability"], "open")

    def test_only_released_tests_request_questions(self):
        self.schedule(2)
        self.rows("course_live_test_attempts", [
            dict(test_id="0", status="submitted", results_published=True,
                 answers=[{"answer": 1}], score=100)
        ])
        detail = self.rows("course_live_tests", [
            dict(id="0", questions=[dict(question="Q", options=["A", "B"], answer_index=1)])
        ])
        groups = self.execute(self.db.get_student_live_test_groups, 7)
        detail.in_.assert_called_once_with("id", ["0"])
        test = groups[-1][1][0]
        self.assertEqual(test["result_questions"][0]["student_option"], "B")
        self.assertNotIn("correct_option", test["result_questions"][0])
        self.assertNotIn("questions", test)

    def test_no_enrollment_or_wrong_identity_never_queries_tests(self):
        with self.assertRaises(PermissionError):
            self.db.get_student_live_test_groups(11)
        self.client.table.assert_not_called()
        self.rows("subject_students", [])
        self.assertEqual(self.execute(self.db.get_student_live_test_groups, 7), [])

    def test_teacher_list_is_scoped_and_paginated(self):
        self.session["teacher_data"] = {"teacher_id": 27}
        q = self.rows("course_live_tests", [{"id": i} for i in range(500)])
        next_page = self.rows("course_live_tests", [{"id": 500}])
        result = self.execute(self.db.get_teacher_live_tests)
        self.assertEqual(len(result), 501)
        q.eq.assert_called_once_with("teacher_id", "27")
        self.assertNotIn("questions", q.select.call_args.args[0])
        q.range.assert_called_once_with(0, 499)
        next_page.eq.assert_called_once_with("teacher_id", "27")
        next_page.range.assert_called_once_with(500, 999)

    def test_resume_preserves_saved_answer_marks_and_original_timer(self):
        self.session["student_data"]["face_embedding"] = [0.1] * 128
        self.rows("course_live_tests", [dict(
            id="t", subject_id=8, title="Algebra", duration_minutes=30,
            scheduled_start="2031-04-01T23:00:00Z", scheduled_end="2031-04-02T02:00:00Z",
            questions=[dict(question="Q", options=["A", "B", "C", "D"], answer_index=2, marks=4)],
        )])
        self.rows("subject_students", [{"student_id": 7, "subjects": {"subject_code": "MTH102"}}])
        self.rows("course_live_test_attempts", [dict(
            id="saved", status="in_progress", started_at="2031-04-01T23:40:00Z",
            answers=[{"answer": 1, "marked_for_review": True}],
        )])
        verification = {
            "verified": True, "matched_face_id": "7",
            "distance": 0.1, "threshold": 0.6,
        }
        with patch.object(self.db, "verify_exam_face", return_value=verification) as verify:
            session = self.execute(self.db.begin_live_test, "t", 7, "frame")
        verify.assert_called_once_with([0.1] * 128, "frame", student_id="7")
        self.assertEqual(session["verification"], verification)
        self.assertEqual(session["course_code"], "MTH102")
        self.assertEqual(session["ends_at"], "2031-04-02T00:10:00+00:00")
        self.assertEqual(session["answers"], [{"answer": 1, "marked_for_review": True}])
        self.assertEqual(session["questions"][0]["max_marks"], 4)
        self.assertNotIn("answer_index", session["questions"][0])

    def test_start_rechecks_deadline_even_when_schedule_was_open(self):
        self.rows("course_live_tests", [dict(
            id="t", subject_id=8, duration_minutes=30,
            scheduled_start="2031-04-01T23:55:00Z", scheduled_end="2031-04-02T00:00:00Z",
        )])
        self.rows("subject_students", [{"student_id": 7}])
        with patch.object(self.db, "verify_exam_face"), self.assertRaisesRegex(ValueError, "deadline"):
            self.execute(self.db.begin_live_test, "t", 7, "frame")
        self.assertEqual(self.client.table.call_count, 2)

    def test_face_rejection_prevents_question_reads_and_attempt_creation(self):
        self.session["student_data"]["face_embedding"] = [0.1] * 128
        with patch.object(self.db, "verify_exam_face", side_effect=PermissionError("Mismatch")) as verify:
            with self.assertRaises(PermissionError):
                self.db.begin_live_test("t", 7, "fresh-frame")
            verify.assert_called_once_with([0.1] * 128, "fresh-frame", student_id="7")
            with self.assertRaises(PermissionError):
                self.db.begin_live_test("t", 8, "fresh-frame")
            self.assertEqual(verify.call_count, 1)
        self.client.table.assert_not_called()

    def test_review_checks_owner_before_reading_attempts(self):
        self.session["teacher_data"] = {"teacher_id": 27}
        self.rows("course_live_tests", [{"teacher_id": 99}])
        with self.assertRaises(PermissionError):
            self.execute(self.db.get_teacher_live_test_review, "test")
        self.client.table.assert_called_once_with("course_live_tests")
