"""Session navigation and response actions without network access."""
from datetime import timedelta
from unittest import TestCase

from src.components.studio_session import StudioSession, now


class StudioSessionTests(TestCase):
    def setUp(self):
        self.studio = StudioSession(("student", 1))

    def test_new_chats_keep_mcp_but_do_not_copy_messages_or_change_other_chats(self):
        for tool in ("notes", "quiz", "plan"):
            with self.subTest(tool=tool):
                studio = StudioSession(("student", 1))
                studio.current.mcp_tool = tool
                studio.select()
                self.assertEqual(studio.current.mcp_tool, tool)
                previous = studio.current
                previous.question("Local lesson", mcp={"tool": tool})
                studio.select()
                self.assertEqual(studio.current.mcp_tool, tool)
                self.assertEqual(studio.current.messages, [])
                studio.current.mcp_tool = ""
                studio.select()
                self.assertEqual(studio.current.mcp_tool, "")
                studio.select(previous.key)
                self.assertEqual(studio.current.mcp_tool, tool)
                self.assertEqual(StudioSession(("student", 2)).current.mcp_tool, "")

    def test_chats_are_session_and_profile_local(self):
        chat = self.studio.current
        chat.question("Show me an example")
        chat.saved = True
        self.studio.select()
        self.assertEqual(self.studio.current.messages, [])
        self.assertTrue(next(self.studio.recent())["saved"])
        self.studio.select(chat.key)
        self.assertEqual(self.studio.current.title, "Show me an example")
        for owner in (("student", 2), ("student", 1)):
            self.assertEqual(list(StudioSession(owner).recent()), [])
        self.studio.clear()
        self.assertEqual(list(self.studio.recent()), [])

    def test_date_groups_are_calendar_days_and_newest_first(self):
        today = now()
        for days in (8, 1, 0, 7):
            chat = self.studio.current
            chat.question(f"Lesson {days}")
            chat.updated = today - timedelta(days=days)
            self.studio.select()
        rows = list(self.studio.recent(today.date()))
        self.assertEqual([row["group"] for row in rows],
                         ["Today", "Yesterday", "Previous 7 Days", "Older"])

    def test_regenerate_preserves_later_turns_and_original_saved_note(self):
        chat = self.studio.current
        chat.mode = "Notes"
        index = chat.question("Summary", {"title": "lecture.pdf", "text": "private"})
        original = chat.answer(index, "Old", ("Q", "A"))
        self.studio.toggle_note(chat.messages[1])
        chat.mode = "Practice"
        chat.answer(chat.question("Quiz me"), "Next", ("Q", "A"))
        chat.answer(index, "New", ("Q", "B"))
        self.assertEqual([m["content"] for m in chat.messages], ["Summary", "New", "Quiz me", "Next"])
        self.assertEqual(chat.messages[1]["mode"], "Notes")
        self.assertEqual(chat.messages[1]["source"], "lecture.pdf")
        self.assertFalse(chat.can_answer(index, None))
        self.assertFalse(chat.can_answer(index, {"title": "lecture.pdf", "text": "other"}))
        self.assertTrue(chat.can_answer(index, {"title": "lecture.pdf", "text": "private"}))
        self.assertNotIn("private", str(chat.messages))
        self.assertEqual(self.studio.notes, {original: "Old"})

    def test_retry_does_not_drop_follow_up_question(self):
        chat = self.studio.current
        first = chat.question("First")
        chat.question("Follow up")
        chat.answer(first, "Answer", ("Q", "A"))
        self.assertEqual([m["content"] for m in chat.messages], ["First", "Answer", "Follow up"])
        self.studio.toggle_note(chat.messages[1])
        self.studio.toggle_note(chat.messages[1])
        self.assertFalse(self.studio.notes)
