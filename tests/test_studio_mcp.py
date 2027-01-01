"""AI Studio's local tools, including the real stdio connection."""

from unittest import TestCase
from unittest.mock import Mock, patch

from src.ai import studio_mcp
from src.ai.studio_guides import TutorQuestion, notes_request
from src.components.studio_session import Conversation, StudioSession


class StudioMcpTests(TestCase):
    def test_composer_switches_before_render_and_ignores_previous_chat_controls(self):
        from src.components import dialog_ai_chat as dialog

        studio = StudioSession(("student", 1))
        state = {"studio_session": studio, "studio_upload": {"title": "lesson.txt"}}
        with patch.object(dialog, "st") as ui, patch.object(dialog, "_CONTROLS") as component:
            # Support both item access and attributes like Streamlit SessionState.
            class Session(dict):
                __setattr__ = dict.__setitem__
            ui.session_state = Session(state)
            component.return_value = Mock(action=None)
            dialog._controls("composer", "studio_composer_" + studio.current.key)
            handlers = component.call_args.kwargs
            for tool in ("notes", "quiz", "plan"):
                handlers[f"on_mcp_{tool}_change"]()
                self.assertEqual(studio.current.mcp_tool, tool)
                self.assertIn("studio_upload", ui.session_state)
            handlers["on_mcp_off_change"]()
            self.assertEqual(studio.current.mcp_tool, "")
            self.assertNotIn("studio_upload", ui.session_state)
            studio.select()
            handlers["on_mcp_notes_change"]()
            self.assertEqual(studio.current.mcp_tool, "")
            ui.rerun.assert_not_called()

    def test_python_definition_gets_an_explanation_and_a_worked_example_offline(self):
        with patch.object(studio_mcp, "_call") as call:
            for prompt in ("what is python", "What is Python?", "WHAT’S PYTHON?",
                           "what is\npython", "Define Python", "What is Python used for?"):
                with self.subTest(prompt=prompt):
                    reply, _ = studio_mcp.run(studio_mcp.settings({"tool": "notes"}), prompt, None)
                    self.assertIn("Python is a programming language.", reply)
                    self.assertIn("print(sum(scores) / len(scores))", reply)
                    self.assertNotIn("Key terms", reply)
                    self.assertNotIn("line 1", reply)
            call.assert_not_called()

    def test_python_learning_requests_get_a_guide_without_summarizing_the_prompt(self):
        with patch.object(studio_mcp, "_call") as call:
            for prompt in ("how learn python make step guide for me", "How can I learn Python step-by-step?",
                           "Python for beginners", "Teach me Python from scratch"):
                with self.subTest(prompt=prompt):
                    reply, key = studio_mcp.run(studio_mcp.settings({"tool": "notes"}), prompt, None)
                    self.assertIn("Python for beginners", reply)
                    self.assertIn("def average(scores)", reply)
                    self.assertIn("6. Build the tracker", reply)
                    self.assertNotIn("line 1", reply)
                    self.assertNotIn("Key terms", reply)
                    self.assertIsNone(key)
            call.assert_not_called()

    def test_other_questions_require_a_choice_and_never_become_extracted_notes(self):
        for prompt in ("What is a Python decorator?", "what is gravity", "Explain gravity", "How do I learn Spanish?",
                       "Make a study guide for me", "Photosynthesis",
                       "can u help me for new year resolution", "pls suggest weekend goals",
                       "ayúdame a planificar mis estudios"):
            with self.subTest(prompt=prompt), self.assertRaises(TutorQuestion):
                notes_request(prompt)

    def test_single_extracted_copy_requires_a_choice_even_if_it_looks_like_a_lesson(self):
        prompt = "My question is how to start learning"
        result = {"key_points": [{"text": prompt.upper() + ".", "source_line": 1}]}
        options = studio_mcp.settings({"tool": "notes"})
        with patch.object(studio_mcp, "_call", return_value=result) as extract:
            with self.assertRaises(TutorQuestion):
                studio_mcp.generate(options, prompt, None)
            extract.assert_awaited_once()
            self.assertEqual(studio_mcp.generate(options, prompt, {"text": prompt}), result)
            self.assertEqual(studio_mcp.generate(options, prompt + "\nA second sentence.", None), result)

    def test_question_choice_switches_followups_to_tutor_without_sending_local_material(self):
        from streamlit.testing.v1 import AppTest
        from src.ai.studio import studio_prompt
        from src.components import dialog_ai_chat as dialog

        chat = Conversation(mode="Notes", mcp_tool="notes")
        chat.answer(chat.question("Private lesson", mcp={"tool": "notes"}), "Local notes", None)
        prompt = "can u help me for new year resolution"
        index = chat.question("Study notes", task=prompt, mcp=studio_mcp.settings({"tool": "notes"}))
        app = AppTest.from_string("""
import streamlit as st
from src.components.dialog_ai_chat import _answer, _question_options
chat = st.session_state.chat
pending = st.session_state.pop("studio_pending", None)
if pending is not None:
    _answer(chat, pending, None)
elif chat.messages[-1].get("needs_tutor"):
    _question_options(chat, len(chat.messages) - 1)
""", default_timeout=20)
        app.session_state.chat = chat
        app.session_state.studio_pending = index
        app.session_state.studio_upload = {"title": "private.txt", "text": "Private lesson"}
        with patch.object(dialog, "_request_ai_response", return_value="Choose one habit.") as tutor:
            app.run()
            self.assertFalse(app.exception)
            tutor.assert_not_called()
            self.assertEqual(chat.messages[-1]["content"], prompt)
            self.assertEqual([button.label for button in app.button], ["Ask online tutor", "Attach a lesson"])
            app.button(key=f"tutor_{chat.key}_{index}").click().run()
            self.assertFalse(app.exception)
            tutor.assert_called_once_with(studio_prompt(prompt, "Understand"), [])
        self.assertNotIn("studio_upload", app.session_state)
        self.assertEqual((chat.mcp_tool, chat.mode), ("", "Understand"))
        followup = chat.question("Give me an example")
        self.assertEqual([m["content"] for m in chat.ai_history(followup)], [prompt, "Choose one habit."])

    def test_old_copy_back_is_recoverable_but_attachments_are_preserved(self):
        from src.components.dialog_ai_chat import _visible_messages

        chat = Conversation(mcp_tool="notes")
        prompt = "a long request with an abbreviated preview"
        index = chat.question("Study notes · a long request…", task=prompt, mcp={"tool": "notes"})
        chat.answer(index, "Copy", None, study_result={"key_points": [{"text": prompt}]})
        view = _visible_messages(chat.messages)
        self.assertEqual(len(view), 1)
        self.assertTrue(view[0]["needs_tutor"])
        self.assertEqual(view[0]["content"], prompt)
        self.assertEqual(len(chat.messages), 2)
        self.assertNotIn("needs_tutor", chat.messages[index])
        chat.messages[index]["literal_lesson"] = True
        self.assertTrue(_visible_messages(chat.messages)[-1]["needs_tutor"])
        chat.messages[index]["source"] = "lesson.txt"
        self.assertIs(_visible_messages(chat.messages), chat.messages)

    def test_lessons_and_attachments_keep_the_source_path(self):
        for text in ("Python is a programming language.", "How to learn Python\nStart with variables.",
                     "How do plants grow? Plants need light."):
            self.assertIsNone(notes_request(text))
        source = {"text": "How do I learn Python?", "title": "Lesson.txt"}
        reply, _ = studio_mcp.run(studio_mcp.settings({"tool": "notes"}), "", source)
        self.assertIn("line 1", reply)
        self.assertNotIn("quiz score tracker", reply)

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
