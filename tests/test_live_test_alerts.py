"""Exercise the real publish path without contacting Supabase or Telegram."""

import importlib
import os
import sys
from datetime import datetime, timedelta, timezone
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
        self.settings = {
            "TELEGRAM_BOT_TOKEN": "fake-token",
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
        client.table.side_effect = {"subjects": subjects, "course_live_tests": tests}.__getitem__
        subjects.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value.data = [1]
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
        self.save.return_value.data = []
        with self.assertRaises(RuntimeError):
            self.db.create_live_test(**self.fields)
        self.fields["note"]["teacher_id"] = 43
        with self.assertRaises(PermissionError):
            self.db.create_live_test(**self.fields)
        self.post.assert_not_called()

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
