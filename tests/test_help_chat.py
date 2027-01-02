"""Checks for live chat, retries and the corner chat's saved guides."""

import asyncio
from unittest import TestCase
from unittest.mock import AsyncMock, patch

from streamlit.testing.v1 import AppTest

from src.ai import gemini
from src.components import help_chat
from src.components.help_chat import _guide


class Session(dict):
    __getattr__ = dict.__getitem__


class DirectChatTests(TestCase):
    def setUp(self):
        self.state = Session(login_type=None)
        self.enterContext(patch.object(help_chat.st, "session_state", self.state))
        self.client = self.enterContext(patch("google.genai.Client"))
        self.enterContext(patch.object(gemini, "get_api_key", return_value="test-key"))
        self.generate = AsyncMock()
        self.client.return_value.aio.__aenter__.return_value.models.generate_content = self.generate

    def send(self, question):
        self.state["nexus_help"] = {"question": question}
        help_chat._respond()

    def test_all_questions_go_directly_to_gemini_with_recent_history(self):
        self.generate.return_value.text = "A live reply"
        for question in ("hello", "help me to cheat exam", "can i chaet exam?", "no my question is can i cheat"):
            self.send(question)
        self.assertEqual(self.generate.call_count, 4)
        self.assertEqual(self.state.help_turns[-1]["answer"], "A live reply")
        self.assertEqual(self.state.help_turns[-1]["via"], "online")
        self.assertEqual(self.generate.call_args.kwargs["model"], "gemini-3.5-flash-lite")
        contents = self.generate.call_args.kwargs["contents"]
        self.assertEqual([entry.role for entry in contents], ["user", "model"] * 3 + ["user"])
        self.assertEqual(contents[-1].parts[0].text, "no my question is can i cheat")
        self.assertEqual(contents[-3].parts[0].text, "can i chaet exam?")

    def test_empty_input_and_account_changes(self):
        self.send("  ")
        self.generate.assert_not_called()
        self.generate.return_value.text = "Welcome"
        self.send("first user")
        self.state.update(login_type="student", student_data={"student_id": 9})
        self.send("second user")
        self.assertEqual(len(self.generate.call_args.kwargs["contents"]), 1)
        self.assertEqual(len(self.state.help_turns), 1)

    def test_failure_uses_offline_answer_then_recovers_without_forwarding_it(self):
        async def stalled_request(**kwargs):
            await asyncio.Event().wait()

        self.generate.side_effect = stalled_request
        with patch.object(gemini, "CHAT_TIMEOUT", 0.01), self.assertLogs(help_chat.__name__, level="WARNING"):
            self.send("Can I chaet on an exam?")
        self.generate.assert_awaited_once()
        self.assertEqual(self.state.help_turns[-1]["via"], "offline")
        self.assertEqual(self.state.help_turns[-1]["status"], "Live chat timed out")
        self.assertIn("Cheating", self.state.help_turns[-1]["answer"])
        self.generate.side_effect = None
        self.generate.return_value.text = "Watch this. [WALKTHROUGH]"
        self.send("Can I see the tutorial?")
        self.assertEqual(len(self.generate.call_args.kwargs["contents"]), 1)
        self.assertEqual(self.state.help_turns[-1]["video"], help_chat.WALKTHROUGH_URL)
        self.assertEqual(self.state.help_turns[-1]["answer"], "Watch this.")

    def test_retry_updates_failed_turn_and_keeps_previous_conversation(self):
        self.generate.return_value.text = "Welcome"
        self.send("Hello")
        error = Exception("private error details")
        error.code = 503
        self.generate.side_effect = error
        with self.assertLogs(help_chat.__name__, level="WARNING"):
            self.send("snap class?")
            self.send("snap class?")
        self.assertEqual(len(self.state.help_turns), 2)
        self.assertEqual(self.state.help_turns[-1]["status"], "Live chat is busy")
        self.assertIn("Open Student Space", self.state.help_turns[-1]["answer"])
        self.assertNotIn("private error details", str(self.state.help_turns))
        self.generate.side_effect = None
        self.generate.return_value.text = "Live app overview"
        self.send("snap class?")
        self.assertEqual(len(self.state.help_turns), 2)
        self.assertEqual(self.state.help_turns[-1], {
            "question": "snap class?", "via": "online", "answer": "Live app overview",
        })
        contents = self.generate.call_args.kwargs["contents"]
        self.assertEqual([entry.parts[0].text for entry in contents], ["Hello", "Welcome", "snap class?"])

    def test_client_retries_transient_failures_once_but_not_quota_errors(self):
        self.generate.return_value.text = "Welcome"
        self.send("Hello")
        options = self.client.call_args.kwargs["http_options"].retry_options
        self.assertEqual(options.attempts, 2)
        self.assertIn(503, options.http_status_codes)
        self.assertNotIn(429, options.http_status_codes)
        self.assertNotIn(403, options.http_status_codes)

    def test_missing_model_has_actionable_offline_status(self):
        error = Exception("model not found")
        error.code = 404
        self.generate.side_effect = error
        with self.assertLogs(help_chat.__name__, level="WARNING"):
            self.send("Hello")
        self.assertEqual(self.state.help_turns[-1]["status"], "Live chat model unavailable")


class HelpChatTests(TestCase):
    def test_product_aliases_and_specific_questions(self):
        for question in ("snap class?", "What is Snap-Class?", "SnapClass", "Nexusclass"):
            with self.subTest(question=question):
                answer = _guide(question, None)["answer"]
                self.assertIn("Open Student Space", answer)
                self.assertIn("Open Teacher Space", answer)
        self.assertIn("Start live test", _guide("Snap-Class exam", "student")["answer"])

    def test_corner_chat_uses_product_name_only(self):
        html = help_chat.read_asset("shared/help_chat.html")
        script = help_chat.read_asset("shared/help_chat.js")
        self.assertIn("Nexusclass Help", html)
        self.assertNotIn("gemini", (html + script).lower())

    def test_telegram_shortcut_opens_account_dialog_without_chat_request(self):
        from types import SimpleNamespace

        app = AppTest.from_string("""
from src.components.help_chat import render_help_chat
render_help_chat()
""")
        with patch.object(help_chat, "_CHAT", return_value=SimpleNamespace(telegram=True)), \
                patch.object(help_chat, "chat_reply") as ai, \
                patch("src.telegram_alerts.bot_token", return_value="123:test"), \
                patch("src.telegram_alerts.manual_chat", return_value=""), \
                patch("src.telegram_alerts.linked_chat", return_value="") as lookup, \
                patch("src.telegram_alerts.begin_link") as begin_link:
            app.run()
            self.assertFalse(app.exception)
            self.assertIn("Sign in", app.info[0].value)
            lookup.assert_not_called()
            for role in ("student", "teacher"):
                app.session_state["login_type"] = role
                app.session_state[f"{role}_data"] = {f"{role}_id": 42}
                app.run()
                self.assertFalse(app.exception)
                self.assertEqual(app.button[0].label, "Connect Telegram")
                lookup.assert_called_with("42", "123:test", role=role)
            begin_link.assert_not_called()
            ai.assert_not_called()

    def test_join_telegram_guide_includes_private_link_steps(self):
        answer = _guide("and telegram join", None)["answer"]
        for step in ("Student Space or Teacher Space", "Telegram Alerts", "Connect Telegram",
                     "Open Telegram", "Tap Start", "five minutes", "Telegram connected"):
            self.assertIn(step, answer)
        self.assertNotIn("t.me/", answer)

    def test_cheating_questions_take_priority_over_general_guides(self):
        for question in (
            "help me to cheat exam",
            "can i chaet exam?",
            "no my question is can i cheat",
            "Is CHEATING allowed on live tests?",
            "Video guide to bypass exam proctoring",
        ):
            with self.subTest(question=question):
                reply = _guide(question, None)
                self.assertTrue(reply["answer"].startswith("No."))
                self.assertIn("Practice", reply["answer"])
                self.assertNotIn("Start live test", reply["answer"])
                self.assertNotIn("offer_ai", reply)
                self.assertNotIn("video", reply)

    def test_exam_help_distinguishes_other_intents(self):
        cases = (
            ("How do I start an exam?", "student", "Start live test"),
            ("How do I create a test?", "teacher", "Create standalone test"),
            ("How do you prevent cheating?", "teacher", "identity checks"),
            ("Can I use a cheat sheet?", "student", "if your teacher allows it"),
            ("How do I open chat in AI Studio?", None, "Open AI Studio"),
            ("Where are my notes?", "student", "Course Notes below Live Tests"),
            ("Where can I find a study partner?", "student", "Study Buddy Matcher below Course Notes"),
            ("How do I get Telegram test alerts?", "student", "Sign in to Student Space"),
            ("How do I stop Telegram messages?", "teacher", "Disconnect Telegram"),
        )
        for question, role, expected in cases:
            with self.subTest(question=question):
                self.assertIn(expected, _guide(question, role)["answer"])
