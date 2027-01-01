"""Offline downloads for the bundled study tools."""

from datetime import datetime
from io import BytesIO
from unittest import TestCase
from zoneinfo import ZoneInfo

from docx import Document
from streamlit.testing.v1 import AppTest

from nexusclass_mcp import study
from src.ai.studio_files import calendar_file, word_file
from src.ai.studio_guides import notes_request
from src.components.studio_session import StudioSession


def document_text(data):
    return "\n".join(p.text for p in Document(BytesIO(data)).paragraphs)


class StudioFileTests(TestCase):
    def test_word_guide_has_exercises_and_indented_examples_instead_of_source_lines(self):
        guide = notes_request("How do I learn Python?")
        text = document_text(word_file("notes", guide))
        self.assertIn("Python for beginners", text)
        self.assertIn("def average(scores):\n    return", text)
        self.assertIn("6. Build the tracker", text)
        self.assertNotIn("(line 1)", text)

    def test_notes_are_readable_and_retain_references(self):
        data = study.notes("गति is motion.\nEnergy is a scalar.", 2)
        text = document_text(word_file("notes", data))
        self.assertIn("गति is motion.  (line 1)", text)
        self.assertIn("Energy is a scalar.  (line 2)", text)

    def test_quiz_key_is_opt_in(self):
        data = study.quiz("Momentum is mass times velocity.", 1, 0)
        worksheet = document_text(word_file("quiz", data))
        self.assertIn("____ is mass times velocity.", worksheet)
        self.assertNotIn("Momentum", worksheet)
        self.assertNotIn("Answer key", worksheet)
        solution = document_text(word_file("quiz", data, answers=True))
        self.assertIn("Answer key\n1.  Momentum  (line 1)", solution)

    def test_plan_has_individual_events_correct_times_and_stable_ids(self):
        data = study.plan(["Energy", "Forces"], 2, 30)
        word = document_text(word_file("plan", data))
        self.assertIn("Day 2", word)
        start = datetime(2027, 1, 1, 0, 10, tzinfo=ZoneInfo("Asia/Kolkata"))
        source = calendar_file(data, start, "1" * 32)
        self.assertTrue(source.endswith(b"END:VCALENDAR\r\n"))
        lines = source.decode().replace("\r\n ", "")
        first, second = lines.split("BEGIN:VEVENT\r\n")[1:]
        self.assertIn("DTSTART:20261231T184000Z\r\nDTEND:20261231T191000Z", first)
        self.assertIn("SUMMARY:Nexusclass · Day 1 · Energy", first)
        self.assertNotIn("Forces", first)
        self.assertIn("DTSTART:20270101T184000Z", second)
        self.assertIn("SUMMARY:Nexusclass · Day 2 · Forces", second)
        self.assertIn("Recall from memory", second)
        self.assertIn("UID:" + "1" * 32 + "-2@nexusclass.local", second)
        self.assertEqual(lines.count("CLASS:PRIVATE"), 2)
        self.assertNotIn("ATTENDEE", lines)

    def test_calendar_escapes_source_text_and_folds_utf8_safely(self):
        topic = "แรง" * 25 + ", a;b\\c\r\nATTENDEE:other"
        data = study.plan([topic], 1, 15)
        when = datetime(2027, 12, 31, 18, tzinfo=ZoneInfo("Asia/Kolkata"))
        content = calendar_file(data, when, "2" * 32)
        for line in content.split(b"\r\n"):
            self.assertLessEqual(len(line), 75)
            line.decode("utf-8")
        unfolded = content.decode().replace("\r\n ", "")
        self.assertNotIn("\r\nATTENDEE", unfolded)
        self.assertIn(r"\, a\;b\\c", unfolded)
        with self.assertRaises(ValueError):
            calendar_file(data, when.replace(tzinfo=None), "2" * 32)

    def test_download_dialog_limits_files_to_current_chat(self):
        app = AppTest.from_string("""
import streamlit as st
from src.components.studio_downloads import download_dialog
download_dialog(st.session_state.selected)
""")
        studio = StudioSession((None, None))
        app.session_state["studio_session"] = studio
        chat = studio.current
        for tool, result in [("notes", study.notes("This is a sample.", 1)),
                             ("quiz", study.quiz("Motion is a change of position.", 1, 0)),
                             ("plan", study.plan(["Motion"], 2, 30))]:
            with self.subTest(tool=tool):
                index = chat.question("Sample", mcp={"tool": tool, "minutes": 30})
                chat.answer(index, "Result", None, study_result=result)
                app.session_state["selected"] = chat.messages[-1]
                app.run(timeout=8)
                self.assertFalse(app.exception)
                self.assertEqual(len(app.get("download_button")), 2 if tool == "plan" else 1)
                if tool == "quiz":
                    self.assertFalse(app.checkbox[0].value)
                    app.checkbox[0].check().run()
                    self.assertFalse(app.exception)
        studio.select()
        app.run()
        self.assertTrue(app.warning)
        self.assertFalse(app.get("download_button"))
