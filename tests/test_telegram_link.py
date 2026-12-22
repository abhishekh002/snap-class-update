"""Private chat linking and delivery, using a temporary database and fake Telegram."""

from datetime import datetime, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import requests
from streamlit.testing.v1 import AppTest

from src import telegram_alerts as alerts


TOKEN = "123:fake-secret"


def start(nonce, chat=561):
    return {"message": {
        "text": "/start " + nonce,
        "chat": {"type": "private", "id": chat},
        "from": {"id": chat, "is_bot": False},
    }}


class TelegramLinkTests(TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(alerts, "LINK_DB", Path(tmp) / "links.sqlite3"))
        self.enterContext(patch.object(alerts, "bot_token", return_value=TOKEN))
        self.manual = self.enterContext(patch.object(alerts, "manual_chat", return_value=""))
        self.send = self.enterContext(patch.object(alerts, "send_telegram_message", return_value=True))
        self.updates = []
        self.get = self.enterContext(patch.object(requests, "get", side_effect=self.fake_get))

    def fake_get(self, url, **kwargs):
        self.assertFalse(kwargs["allow_redirects"])
        result = {
            "getMe": {"is_bot": True, "id": 123, "username": "class_test_bot"},
            "getUpdates": self.updates,
        }[url.rsplit("/", 1)[-1]]
        return Mock(status_code=200, json=lambda: {"ok": True, "result": result})

    def publish(self, teacher):
        alerts.notify_live_test_published(
            teacher_id=teacher, title="Geography", scheduled_start=datetime.now(timezone.utc),
            duration_minutes=30, topics=["Rivers"],
        )

    def test_personal_link_delivery_and_unlink(self):
        pending = alerts.begin_link("42", TOKEN)
        self.assertRegex(pending["url"], r"^https://t[.]me/class_test_bot[?]start=nx_[a-zA-Z0-9_-]{32}$")
        self.assertNotIn(TOKEN, str(pending))
        self.updates.append(start(pending["nonce"]))
        self.assertTrue(alerts.complete_link("42", TOKEN, pending))
        self.assertFalse(pending)
        self.assertEqual(alerts.linked_chat("42", "123:rotated"), "561")
        self.assertEqual(alerts.linked_chat("42", "124:another_bot"), "")
        self.publish("43")
        self.send.assert_not_called()
        self.publish("42")
        self.assertEqual(self.send.call_args.args[1], "561")
        self.manual.return_value = "777"
        self.publish("42")
        self.assertEqual(self.send.call_args.args[1], "777")
        self.manual.return_value = ""
        alerts.disconnect_chat("42", TOKEN)
        with self.assertRaises(alerts.LinkError):
            alerts.complete_link("42", TOKEN, pending)
        self.publish("42")
        self.assertEqual(self.send.call_count, 2)

    def test_reject_groups_bots_forwards_and_unrelated_chats(self):
        pending = alerts.begin_link("42", TOKEN)
        nonce = pending["nonce"]
        self.updates.extend([start(nonce) for _ in range(4)])
        self.updates[0]["message"]["chat"]["type"] = "group"
        self.updates[1]["message"]["from"]["is_bot"] = True
        self.updates[2]["message"]["forward_origin"] = {"type": "user"}
        self.updates[3]["message"]["from"]["id"] = 999
        self.updates.extend([start("other"), {"message": {"text": "/start"}}, {}, start(nonce, -1)])
        self.assertFalse(alerts.complete_link("42", TOKEN, pending))
        self.assertFalse(alerts.LINK_DB.exists())
        self.send.assert_not_called()

    def test_expired_and_wrong_owner_never_poll(self):
        pending = alerts.begin_link("42", TOKEN)
        self.get.reset_mock()
        for teacher, token in (("43", TOKEN), ("42", "999:other")):
            with self.assertRaises(alerts.LinkError):
                alerts.complete_link(teacher, token, pending)
        pending["expires"] = 0
        with self.assertRaises(alerts.LinkError):
            alerts.complete_link("42", TOKEN, pending)
        self.get.assert_not_called()

    def test_connections_cannot_be_reassigned_while_active(self):
        for teacher, chat in (("42", 561), ("43", 561), ("42", 562)):
            pending = alerts.begin_link(teacher, TOKEN)
            self.updates.append(start(pending["nonce"], chat))
            if len(self.updates) == 1:
                self.assertTrue(alerts.complete_link(teacher, TOKEN, pending))
            else:
                with self.assertRaises(alerts.LinkError):
                    alerts.complete_link(teacher, TOKEN, pending)
        self.assertEqual(alerts.linked_chat("42", TOKEN), "561")
        self.assertEqual(alerts.linked_chat("43", TOKEN), "")

    def test_student_link_is_bound_to_role_and_separate_from_existing_teacher(self):
        pending = alerts.begin_link("42", TOKEN)
        self.updates.append(start(pending["nonce"], 700))
        self.assertTrue(alerts.complete_link("42", TOKEN, pending))
        student = alerts.begin_link("42", TOKEN, role="student")
        self.updates.append(start(student["nonce"], 800))
        with self.assertRaises(alerts.LinkError):
            alerts.complete_link("42", TOKEN, student, role="teacher")
        self.assertTrue(alerts.complete_link("42", TOKEN, student, role="student"))
        self.assertEqual(alerts.linked_chat("42", TOKEN, role="student"), "800")
        self.assertEqual(alerts.linked_chat("42", TOKEN), "700")
        alerts.disconnect_chat("42", TOKEN, role="student")
        self.assertFalse(alerts.linked_chat("42", TOKEN, role="student"))
        self.assertEqual(alerts.linked_chat("42", TOKEN), "700")

    def test_student_dialog_ignores_teacher_manual_mapping_and_role_switch(self):
        self.manual.return_value = "800"
        app = AppTest.from_string("""
from src.components.dialog_telegram import telegram_alerts_dialog
telegram_alerts_dialog()
""")
        app.session_state["login_type"] = "student"
        app.session_state["student_data"] = {"student_id": 42}
        app.run()
        self.assertIn("enrolled subjects", app.markdown[0].value)
        app.button[0].click().run()
        nonce = app.session_state["telegram_pending"]["nonce"]
        self.updates.append(start(nonce, 900))
        app.run()
        self.assertIn("Telegram connected", app.success[0].value)
        self.assertEqual(alerts.linked_chat("42", TOKEN, role="student"), "900")
        app.run()
        app.button[0].click().run()
        self.assertFalse(alerts.linked_chat("42", TOKEN, role="student"))
        self.manual.assert_not_called()
        app.run()
        app.button[0].click().run()
        self.updates.append(start(app.session_state["telegram_pending"]["nonce"], 901))
        app.session_state["login_type"] = "teacher"
        app.session_state["teacher_data"] = {"teacher_id": 42}
        app.run()
        self.assertIn("administrator", app.info[0].value)
        self.assertNotIn("telegram_pending", app.session_state)
        self.assertFalse(alerts.linked_chat("42", TOKEN))
        self.assertFalse(alerts.linked_chat("42", TOKEN, role="student"))
        self.assertFalse(app.exception)
        self.send.assert_not_called()

    def test_dashboard_alerts_button_precedes_navigation_for_both_roles(self):
        with patch.dict(sys.modules, {
            "src.database.config": Mock(),
            "src.pipelines.face_pipeline": Mock(),
            "src.pipelines.voice_pipeline": Mock(),
        }):
            for role in ("student", "teacher"):
                with self.subTest(role=role):
                    app = AppTest.from_string("""
import streamlit as st
from unittest.mock import patch
from src.screens import student_screen, teacher_screen
if st.session_state.login_type == "student":
    with patch.object(student_screen, "_student_dashboard_sections"):
        student_screen.student_dashboard()
else:
    with patch.object(teacher_screen, "teacher_tab_take_attendance"):
        teacher_screen.teacher_dashboard()
""", default_timeout=20)
                    app.session_state["login_type"] = role
                    app.session_state[f"{role}_data"] = {f"{role}_id": 42}
                    app.run()
                    self.assertFalse(app.exception)
                    self.assertEqual(app.button[0].label, "Telegram Alerts")
                    app.button[0].click().run()
                    self.assertFalse(app.exception)
                    self.assertIn("Connect Telegram", [button.label for button in app.button])
        self.get.assert_not_called()
        self.send.assert_not_called()

    def test_transport_failure_does_not_display_credentials(self):
        self.get.side_effect = requests.Timeout("Request failed for " + TOKEN)
        with self.assertRaises(alerts.LinkError) as error:
            alerts.begin_link("42", TOKEN)
        self.assertNotIn(TOKEN, str(error.exception))

    def test_teacher_dialog_connects_and_disconnects(self):
        app = AppTest.from_string("""
import streamlit as st
from src.components.dialog_telegram import telegram_alerts_dialog
telegram_alerts_dialog()
""").run()
        self.assertIn("Sign in", app.info[0].value)
        self.get.assert_not_called()
        app.session_state["login_type"] = "teacher"
        app.session_state["teacher_data"] = {"teacher_id": 42}
        app.run()
        self.assertEqual(app.button[0].label, "Connect Telegram")
        app.button[0].click().run()
        self.assertEqual(len(app.get("link_button")), 1)
        self.updates.append(start(app.session_state["telegram_pending"]["nonce"]))
        app.run()
        self.assertIn("Telegram connected", app.success[0].value)
        self.assertFalse(app.get("link_button"))
        app.run()
        self.assertEqual(app.button[0].label, "Disconnect Telegram")
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertFalse(alerts.linked_chat("42", TOKEN))
        self.send.assert_not_called()
