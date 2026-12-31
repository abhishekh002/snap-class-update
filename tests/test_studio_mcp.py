"""AI Studio's local tools, including the real stdio connection."""

from unittest import TestCase
from unittest.mock import patch

from src.ai import studio_mcp
from src.components.studio_session import Conversation, StudioSession


class StudioMcpTests(TestCase):
    def test_local_text_and_answers_do_not_enter_online_history(self):
        chat = Conversation()
        chat.answer(chat.question("Hello"), "Hi", None)
        index = chat.question("Private topic", task="Personal notes", mcp={"tool": "quiz"})
        chat.answer(index, "Private quiz", None, answer_key="Solution")
        chat.mcp_tool = ""
        index = chat.question("Next")
        self.assertEqual([turn["content"] for turn in chat.ai_history(index)], ["Hello", "Hi"])
        self.assertEqual(chat.messages[2]["mcp"]["tool"], "quiz")
        studio = StudioSession(None, current=chat)
        studio.toggle_note(chat.messages[3])
        self.assertIn("Solution", next(iter(studio.notes.values())))

    def test_invalid_input_never_starts_a_process(self):
        with patch.object(studio_mcp, "_call") as call:
            for event in ({"tool": "anything"}, {"tool": "notes", "count": 21},
                          {"tool": "plan", "days": 0}, {"tool": "quiz", "count": True}):
                with self.assertRaises(ValueError):
                    studio_mcp.settings(event)
            with self.assertRaises(ValueError):
                studio_mcp.run({"tool": "notes", "count": 4}, "", {"image": b"no text"})
            with self.assertRaises(ValueError):
                studio_mcp.run({"tool": "plan", "days": 1, "minutes": 10}, "One,Two", None)
            call.assert_not_called()

    def test_file_and_plan_have_different_inputs(self):
        source = {"text": "Document content", "title": "Lesson.txt"}
        name, args = studio_mcp.arguments(studio_mcp.settings({"tool": "notes"}), "Draft", source)
        self.assertEqual((name, args), ("make_study_notes", {"text": "Document content", "max_points": 6}))
        name, args = studio_mcp.arguments(studio_mcp.settings({"tool": "plan"}), "Light, Sound", source)
        self.assertEqual((name, args), ("create_study_plan", {
            "topics": ["Light", "Sound"], "days": 7, "minutes_per_day": 30,
        }))

    def test_mcp_quiz_separates_answers_and_escapes_source_markup(self):
        text = "Momentum is mass times velocity.\n![img](https://example.invalid) is a test."
        reply, key = studio_mcp.run(studio_mcp.settings({"tool": "quiz"}), text, None)
        self.assertIn("Practice quiz", reply)
        self.assertNotIn("Momentum", reply)
        self.assertIn("Momentum", key)
        self.assertNotIn("![img](", reply + key)
