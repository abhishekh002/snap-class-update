"""Exercise the real publish path without contacting Supabase or Telegram."""

import importlib
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import requests

from src import telegram_alerts as alerts


class LiveTestAlertTests(TestCase):
    @classmethod
    def setUpClass(cls):
        config = SimpleNamespace(get_supabase_admin_client=Mock())
        cls.enterClassContext(patch.dict(sys.modules, {"src.database.config": config}))
        cls.db = importlib.import_module("src.database.live_tests_db")

    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(alerts, "LINK_DB", Path(tmp) / "links.sqlite3"))
        self.settings = {
            "TELEGRAM_BOT_TOKEN": "123:fake-token",
            "TELEGRAM_BOT_CHAT_ID": "9001",
            "TELEGRAM_LIVE_TEST_CHATS": {"42": "8123", "43": "8124"},
        }
        self.enterContext(patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": ""}))
        self.enterContext(patch.object(alerts.st, "secrets", self.settings))
        self.session = {"teacher_data": {"teacher_id": 42}}
        self.enterContext(patch.object(alerts.st, "session_state", self.session))
        self.post = self.enterContext(patch.object(requests, "post"))
        self.post.return_value = Mock(status_code=200, json=lambda: {"ok": True})
        client = self.enterContext(patch.object(self.db, "get_supabase_admin_client")).return_value
        subjects, tests = Mock(), Mock()
        self.roster = Mock()
        client.table.side_effect = {
            "subjects": subjects, "course_live_tests": tests, "subject_students": self.roster,
        }.__getitem__
        subjects.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value.data = [
            {"subject_id": 5, "name": "Programming"}
        ]
        self.enrolled = self.roster.select.return_value.eq.return_value.order.return_value.range.return_value.execute
        self.enrolled.return_value.data = [{"student_id": i} for i in (7, 7, 8, 9)]
        self.save = tests.insert.return_value.execute
        self.save.return_value.data = [{"id": "saved"}]
        start = datetime.now(timezone.utc).replace(hour=4, minute=30) + timedelta(days=2)
        self.fields = dict(
            note={"id": "note", "subject_id": 5, "teacher_id": 42},
            title="Class test", topics=["Arrays", "Loops"],
            scheduled_start=start, scheduled_end=start + timedelta(hours=1), duration_minutes=30,
            questions=[{"question": "private-question", "options": ["secret-answer", "B", "C", "D"],
                        "answer_index": 0}],
        )

    def test_only_scheduling_fields_go_to_the_publishing_teacher(self):
        self.assertEqual(self.db.create_live_test(**self.fields), {"id": "saved"})
        self.post.assert_called_once()
        request = self.post.call_args.kwargs
        self.assertFalse(request["allow_redirects"])
        self.assertEqual(request["timeout"], 3)
        body = request["json"]
        self.assertEqual(body["chat_id"], "8123")
        for value in ("Class test", "10:00 AM IST", "30 minutes", "Arrays, Loops"):
            self.assertIn(value, body["text"])
        for value in ("private-question", "secret-answer", "answer_index", "teacher_id", "student"):
            self.assertNotIn(value, str(body))

        self.fields["note"].update(teacher_id=43, _standalone_external=True)
        self.session["teacher_data"]["teacher_id"] = 43
        self.db.create_live_test(**self.fields)
        self.assertEqual(self.post.call_args.kwargs["json"]["chat_id"], "8124")

    def test_failed_save_or_wrong_owner_never_sends(self):
        self.link_students(("7", "707"))
        self.save.return_value.data = []
        with self.assertRaises(RuntimeError):
            self.db.create_live_test(**self.fields)
        self.fields["note"]["teacher_id"] = 43
        with self.assertRaises(PermissionError):
            self.db.create_live_test(**self.fields)
        self.post.assert_not_called()
        self.roster.select.assert_not_called()

    def link_students(self, *pairs):
        with alerts._links("student") as (db, table):
            db.executemany(f"INSERT INTO {table} (bot, student, chat) VALUES ('123', ?, ?)", pairs)

    def publish_and_wait(self):
        with ThreadPoolExecutor(max_workers=2) as pool, patch.object(alerts, "_deliveries", pool):
            self.assertEqual(self.db.create_live_test(**self.fields), {"id": "saved"})
        return [call.kwargs["json"] for call in self.post.call_args_list]

    def test_student_notices_only_go_to_linked_enrolled_students(self):
        self.link_students(("7", "707"), ("8", "808"), ("10", "1010"), ("9", "909"))
        alerts.disconnect_chat("9", "123:fake-token", role="student")
        messages = self.publish_and_wait()
        self.roster.select.assert_called_once_with("student_id")
        self.roster.select.return_value.eq.assert_called_once_with("subject_id", "5")
        self.assertCountEqual([m["chat_id"] for m in messages], ["8123", "707", "808"])
        for message in messages:
            if message["chat_id"] == "8123":
                continue
            for detail in ("Programming", "Class test", "10:00 AM IST", "30 minutes",
                           "Arrays, Loops", "Student Space"):
                self.assertIn(detail, message["text"])
            for hidden in ("private-question", "secret-answer", "answer_index", "student_id", "teacher_id"):
                self.assertNotIn(hidden, message["text"])

    def test_standalone_publish_works_without_teacher_chat_and_reads_all_pages(self):
        self.link_students(("7", "707"), ("888", "8880"))
        self.settings["TELEGRAM_LIVE_TEST_CHATS"] = {}
        self.fields["note"]["_standalone_external"] = True
        self.enrolled.side_effect = [
            SimpleNamespace(data=[{"student_id": i} for i in range(1, 501)]),
            SimpleNamespace(data=[{"student_id": 888}]),
        ]
        messages = self.publish_and_wait()
        self.assertCountEqual([m["chat_id"] for m in messages], ["707", "8880"])
        self.assertEqual(self.enrolled.call_count, 2)

    def test_shared_chat_gets_one_copy_and_other_deliveries_survive_timeout(self):
        self.link_students(("7", "8123"), ("8", "808"), ("9", "909"))

        def deliver(url, **kwargs):
            if kwargs["json"]["chat_id"] == "808":
                raise requests.Timeout("123:fake-token")
            return Mock(status_code=200, json=lambda: {"ok": True})

        self.post.side_effect = deliver
        with self.assertLogs(alerts.logger, level="WARNING") as logs:
            messages = self.publish_and_wait()
        self.assertCountEqual([m["chat_id"] for m in messages], ["8123", "808", "909"])
        self.assertNotIn("fake-token", str(logs.output))
        self.save.assert_called_once()

    def test_enrollment_failure_preserves_publish_and_teacher_notice(self):
        self.link_students(("7", "707"))
        self.enrolled.side_effect = RuntimeError("Roster unavailable")
        with self.assertLogs(alerts.logger, level="WARNING"):
            messages = self.publish_and_wait()
        self.assertEqual([m["chat_id"] for m in messages], ["8123"])
        self.save.assert_called_once()

    def test_no_admin_fallback_or_group_chats(self):
        for mapping in ({}, {"42": "-123"}, {"42": "@channel"}):
            self.settings["TELEGRAM_LIVE_TEST_CHATS"] = mapping
            with patch.object(alerts.logger, "warning"):
                self.assertEqual(self.db.create_live_test(**self.fields), {"id": "saved"})
        self.settings.pop("TELEGRAM_LIVE_TEST_CHATS")
        self.db.create_live_test(**self.fields)
        self.post.assert_not_called()

    def test_timeout_never_retries_insert_or_logs_token(self):
        self.post.side_effect = requests.Timeout("URL includes fake-token")
        with self.assertLogs(alerts.logger, level="WARNING") as logs:
            self.assertEqual(self.db.create_live_test(**self.fields), {"id": "saved"})
        self.assertNotIn("fake-token", str(logs.output))
        self.save.assert_called_once()
        self.post.assert_called_once()

    def test_long_text_keeps_schedule_and_fits_one_message(self):
        self.fields.update(title="A" * 5000, topics=["B" * 5000])
        self.db.create_live_test(**self.fields)
        text = self.post.call_args.kwargs["json"]["text"]
        self.assertLessEqual(len(text), 4096)
        self.assertIn("10:00 AM IST", text)
        self.assertIn("30 minutes", text)
