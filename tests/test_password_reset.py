import importlib
import os
import smtplib
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import requests

from src.components import reset_delivery as delivery


class PasswordResetTests(TestCase):
    @classmethod
    def setUpClass(cls):
        config = SimpleNamespace(supabase=Mock())
        cls.enterClassContext(patch.dict(sys.modules, {"src.database.config": config}))
        cls.reset = importlib.import_module("src.components.password_reset")
        cls.db = importlib.import_module("src.database.db")

    def setUp(self):
        self.settings = {
            "password_reset_secret": "test-only-reset-secret-with-32-characters",
            "GMAIL_SMTP_EMAIL": "sender@example.test",
            "GMAIL_APP_PASSWORD": "mock app password",
            "TELEGRAM_BOT_TOKEN": "test-bot-token",
            "TELEGRAM_BOT_CHAT_ID": "1234",
        }
        self.state = {}
        self.enterContext(patch.object(self.reset, "_reset_deadlines", {}))
        env = {name: "" for name in self.settings}
        env.update(SNAPCLASS_PASSWORD_RESET_SECRET="", RESEND_API_KEY="", RESEND_FROM_EMAIL="")
        self.enterContext(patch.dict(os.environ, env))
        self.enterContext(patch.object(delivery.st, "secrets", self.settings))
        self.enterContext(patch.object(delivery.st, "session_state", self.state))
        self.lookup = self.enterContext(patch.object(self.reset, "get_teacher_by_email"))
        self.lookup.return_value = {"teacher_id": 12, "email": "teacher@example.test"}
        self.enterContext(patch.object(self.reset.secure_random, "randbelow", return_value=12345))
        self.smtp = self.enterContext(patch.object(delivery.smtplib, "SMTP"))
        self.client = self.smtp.return_value.__enter__.return_value
        self.post = self.enterContext(patch.object(delivery.requests, "post"))
        self.post.return_value = Mock(status_code=200, json=lambda: {"ok": True})
        self.resend = self.enterContext(patch.object(delivery, "send_password_reset_email"))

    def test_gmail_sends_code_to_teacher_and_only_status_to_admin(self):
        self.reset.request_password_reset(" Teacher@Example.test ")
        self.lookup.assert_called_once_with("teacher@example.test")
        self.smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=10)
        self.client.starttls.assert_called_once()
        self.client.login.assert_called_once_with("sender@example.test", "mockapppassword")
        message = self.client.send_message.call_args.args[0]
        self.assertEqual(message["To"], "teacher@example.test")
        self.assertIn("012345", message.get_content())
        self.resend.assert_not_called()

        pending = self.state["password_reset_otp"]
        self.assertNotIn("code", pending)
        self.assertFalse(self.reset.verify_password_reset_code(pending, "111111"))
        self.assertTrue(self.reset.verify_password_reset_code(pending, "012345"))
        with patch.object(self.reset, "update_teacher_password", return_value=True) as update:
            self.assertTrue(self.reset.finish_password_reset(pending, "example-password"))
            update.assert_called_once_with(12, "example-password")
        self.assertNotIn("password_reset_otp", self.state)
        alerts = [call.kwargs["json"] for call in self.post.call_args_list]
        self.assertEqual(len(alerts), 2)
        self.assertIn("code emailed", alerts[0]["text"])
        self.assertIn("Password changed", alerts[1]["text"])
        for alert in alerts:
            self.assertEqual(alert["chat_id"], "1234")
            self.assertNotIn("012345", alert["text"])
            self.assertNotIn("teacher@example.test", alert["text"])
            self.assertNotIn("example-password", alert["text"])

    def test_unknown_teacher_and_failed_email_do_not_send_alerts(self):
        self.lookup.return_value = None
        self.assertEqual(self.reset.request_password_reset("unknown@example.test"), (False, None))
        self.smtp.assert_not_called()
        self.lookup.return_value = {"teacher_id": 12, "email": "teacher@example.test"}
        self.client.login.side_effect = smtplib.SMTPAuthenticationError(535, b"rejected")
        with self.assertRaises(smtplib.SMTPAuthenticationError):
            self.reset.request_password_reset("teacher@example.test")
        self.assertNotIn("password_reset_otp", self.state)
        self.post.assert_not_called()

    def test_telegram_failure_does_not_prevent_reset_or_log_the_token(self):
        self.post.side_effect = requests.Timeout("URL includes test-bot-token")
        with self.assertLogs(delivery.logger, level="WARNING") as captured:
            self.reset.request_password_reset("teacher@example.test")
            pending = self.state["password_reset_otp"]
            self.assertTrue(self.reset.verify_password_reset_code(pending, "012345"))
            with patch.object(self.reset, "update_teacher_password", return_value=True):
                self.assertTrue(self.reset.finish_password_reset(pending, "example-password"))
        self.assertNotIn("test-bot-token", str(captured.output))
        self.assertNotIn("password_reset_otp", self.state)

    def test_each_successful_send_starts_a_new_full_minute(self):
        email = "teacher@example.test"
        with patch.object(self.reset.time, "monotonic", return_value=100) as clock:
            self.assertTrue(self.reset.request_password_reset(email)[0])
            first = self.state["password_reset_otp"]
            self.assertEqual(self.reset.reset_resend_wait(email), 60)
            clock.return_value = 159.95
            self.assertGreater(self.reset.reset_resend_wait(" Teacher@Example.test "), 0)
            self.assertEqual(self.reset.request_password_reset(email), (False, "cooldown"))
            self.assertIs(self.state["password_reset_otp"], first)
            self.assertEqual(self.client.send_message.call_count, 1)
            self.assertEqual(self.post.call_count, 1)
            self.state["password_reset_code"] = "012345"
            clock.return_value = 160
            self.assertEqual(self.reset.reset_resend_wait(email), 0)
            with patch.object(self.reset.secure_random, "randbelow", return_value=987654):
                self.assertTrue(self.reset.request_password_reset(email)[0])
            second = self.state["password_reset_otp"]
            self.assertEqual(self.state["password_reset_code"], "")
            self.assertFalse(self.reset.verify_password_reset_code(second, "012345"))
            self.assertTrue(self.reset.verify_password_reset_code(second, "987654"))
            self.state.clear()  # Reopening the app must not bypass the cooldown.
            clock.return_value = 161
            self.assertEqual(self.reset.reset_resend_wait(email), 59)
            self.assertEqual(self.reset.reset_resend_wait("other@example.test"), 0)
            self.assertEqual(self.reset.request_password_reset(email), (False, "cooldown"))
            self.assertEqual(self.client.send_message.call_count, 2)

    def test_failed_delivery_releases_lock_and_minute_starts_after_delivery(self):
        email = "teacher@example.test"
        with patch.object(self.reset.time, "monotonic", return_value=100) as clock:
            self.client.send_message.side_effect = RuntimeError("unavailable")
            with self.assertRaises(RuntimeError):
                self.reset.request_password_reset(email)
            self.assertEqual(self.reset.reset_resend_wait(email), 0)

            def during_send(*args, **kwargs):
                self.assertEqual(self.reset.request_password_reset(email), (False, "cooldown"))
                clock.return_value = 107

            self.client.send_message.side_effect = during_send
            self.assertTrue(self.reset.request_password_reset(email)[0])
            self.assertEqual(self.reset.reset_resend_wait(email), 60)

    def test_resend_configuration_and_expiry(self):
        self.settings.clear()
        self.settings.update(password_reset_secret="test-only", resend_api_key="test-key",
                             resend_from_email="sender@example.test")
        self.reset.request_password_reset("teacher@example.test")
        self.resend.assert_called_once_with("test-key", "sender@example.test", "teacher@example.test", "012345")
        self.smtp.assert_not_called()
        self.post.assert_not_called()
        pending = self.state["password_reset_otp"]
        self.assertEqual(pending["expires_at"] - pending["sent_at"], 600)
        with patch.object(self.reset.time, "time", return_value=pending["expires_at"]):
            self.assertFalse(self.reset.verify_password_reset_code(pending, "012345"))
        pending["attempts"] = 5
        self.assertFalse(self.reset.verify_password_reset_code(pending, "012345"))

    def test_missing_teacher_id_cannot_change_a_different_account(self):
        with patch.object(self.db, "supabase") as database, patch.object(self.db, "hash_pass", return_value="hash"):
            update = database.table.return_value.update.return_value
            update.eq.return_value.select.return_value.execute.return_value.data = []
            self.assertFalse(self.reset.finish_password_reset({"teacher_id": 12}, "example-password"))
            update.eq.assert_called_once_with("teacher_id", 12)
        self.post.assert_not_called()
