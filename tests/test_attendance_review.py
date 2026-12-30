"""Offline attendance regressions. Use synthetic captures and intercept every write."""

import importlib
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image
from streamlit.testing.v1 import AppTest

from src.components.attendance_state import attendance_for_subject
from src.pipelines import voice_pipeline


# AppTest reruns the whole script on widget input. Reopen the same dialog with
# the original arguments to simulate Streamlit's independent dialog reruns.
DASHBOARD = """
import streamlit as st
from src.screens.teacher_screen import teacher_tab_take_attendance
from src.components.dialog_attendance_result import attendance_result_dialog
from src.components.dialog_voice import voice_attendance_dialog

session = st.session_state.get("attendance_session")
dialog = st.session_state.get("review")
if session and session.scan and dialog == "face":
    attendance_result_dialog(session, session.scan, ["Photo 1"])
elif session and session.scan and dialog == "voice":
    voice_attendance_dialog(session, session.scan)
else:
    teacher_tab_take_attendance()
"""


def button(app, label):
    return next(item for item in app.button if item.label == label)


class AttendanceTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(patch.dict(sys.modules, {
            "src.database.config": Mock(),
            "src.pipelines.face_pipeline": Mock(),
        }))
        cls.teacher = importlib.import_module("src.screens.teacher_screen")
        cls.voice = importlib.import_module("src.components.dialog_voice")
        cls.review = importlib.import_module("src.components.dialog_attendance_result")

    def setUp(self):
        db = Mock()
        db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [
            {"students": {"student_id": 11, "name": "Alex", "voice_embedding": [1.0]}},
            {"students": {"student_id": 22, "name": "Sam", "voice_embedding": None}},
            {"students": {"student_id": 33, "name": "Ravi", "voice_embedding": [0.5]}},
        ]
        self.enterContext(patch.object(self.teacher, "supabase", db))
        self.enterContext(patch.object(self.voice, "supabase", db))
        self.subjects = self.enterContext(patch.object(self.teacher, "get_teacher_subject", return_value=[
            {"name": "Math", "subject_code": "M", "subject_id": 8},
            {"name": "English", "subject_code": "E", "subject_id": 9},
        ]))
        self.detect = self.enterContext(patch.object(self.teacher, "predict_attendance"))
        self.match = self.enterContext(patch.object(self.voice, "process_bulk_audio"))
        self.save = self.enterContext(patch.object(self.review, "create_attendance", side_effect=lambda rows: rows))

    def dashboard(self):
        app = AppTest.from_string(DASHBOARD, default_timeout=20)
        app.session_state["teacher_data"] = {"teacher_id": 42}
        app.session_state["login_type"] = "teacher"
        app.run()
        self.assertFalse(app.exception)
        return app

    def face_scan(self, result):
        app = self.dashboard()
        app.session_state["attendance_session"].photos.append(Image.new("RGB", (16, 16)))
        self.detect.return_value = result
        app.run()
        button(app, "Run Face Analysis").click().run()
        self.assertFalse(app.exception)
        app.session_state["review"] = "face"
        return app

    def voice_scan(self, matches):
        app = self.dashboard()
        self.match.return_value = matches
        button(app, "Voice Attendance").click().run()
        app.session_state["review"] = "voice"
        app.audio_input[0].set_value(("clip.wav", b"RIFF", "audio/wav"))
        button(app, "Analyze voice attendance").click().run()
        self.assertFalse(app.exception)
        return app

    def assert_blocked(self, app):
        self.assertFalse(app.data_editor)
        self.assertNotIn("Confirm & Save", [item.label for item in app.button])
        self.assertFalse(app.session_state["attendance_session"].scan.rows)
        self.save.assert_not_called()

    def test_no_faces_unknown_faces_and_out_of_class_matches_are_blocked(self):
        for result in (({}, [], 0), ({}, [], 2), ({999: True}, [], 1), ({11: False}, [], 1)):
            with self.subTest(result=result):
                app = self.face_scan(result)
                self.assertIn("No enrolled faces matched", app.warning[0].value)
                self.assert_blocked(app)

    def test_unmatched_voice_and_missing_profile_are_not_matches(self):
        for scores in ({}, {"22": 0.95}, {"999": 0.98}):
            with self.subTest(scores=scores):
                app = self.voice_scan(scores)
                self.assertIn("No enrolled voices matched", app.warning[0].value)
                self.assert_blocked(app)

    def test_silent_voice_scan_cannot_reach_review(self):
        self.match.side_effect = ValueError("No usable speech detected.")
        app = self.voice_scan({})
        self.assertIn("No usable speech", app.error[0].value)
        self.assert_blocked(app)

    def correct_and_save(self, app):
        editor = app.data_editor[0]
        scanned_at = app.session_state["attendance_session"].scan.logged_at
        self.assertEqual(editor.editing_mode, "fixed")
        self.assertEqual(editor.value["Status"].tolist(), ["Present", "Needs review", "Needs review"])
        self.assertTrue(button(app, "Confirm & Save").disabled)
        self.save.assert_not_called()
        # Seed Streamlit's edit state, including changing a detected student to absent.
        app.session_state[editor.key] = {
            "edited_rows": {0: {"Status": "Absent"}, 1: {"Status": "Present"}, 2: {"Status": "Absent"}},
            "added_rows": [], "deleted_rows": [],
        }
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(button(app, "Confirm & Save").disabled)
        button(app, "Confirm & Save").click().run()
        self.assertFalse(app.exception)
        self.save.assert_called_once()
        rows = self.save.call_args.args[0]
        self.assertEqual([(r["student_id"], r["subject_id"], r["is_present"]) for r in rows],
                         [(11, 8, False), (22, 8, True), (33, 8, False)])
        self.assertEqual({row["logged_at"] for row in rows}, {scanned_at})
        self.assertIsNone(app.session_state["attendance_session"].scan)

    def test_partial_face_scan_requires_review_and_saves_corrections(self):
        app = self.face_scan(({"11": True}, [], 1))
        self.correct_and_save(app)
        self.detect.assert_called_once()
        self.assertFalse(app.session_state["attendance_session"].photos)

    def test_partial_voice_scan_includes_students_without_profiles(self):
        app = self.voice_scan({"11": 0.93})
        self.assertEqual(app.data_editor[0].value["Voice Match"].tolist(), ["0.93", "No profile", "No match"])
        self.correct_and_save(app)
        self.match.assert_called_once()

    def test_review_cannot_save_an_unresolved_or_reassigned_row(self):
        state = {"teacher_data": {"teacher_id": 42}, "login_type": "teacher"}
        session = attendance_for_subject(state, 8)
        scan = session.start_scan()
        scan.rows = [{"ID": 11, "Status": "Present"}, {"ID": 22, "Status": "Needs review"}]
        for edited in (scan.rows, [{"ID": 11, "Status": "Present"}, {"ID": 99, "Status": "Absent"}]):
            with patch.object(self.review, "st", session_state=state) as ui:
                ui.data_editor.return_value = edited
                # Simulate a save event even when the UI disables the button.
                ui.columns.side_effect = [
                    [Mock(), Mock(), Mock()],
                    [Mock(button=Mock(return_value=False)), Mock(button=Mock(return_value=True))],
                ]
                self.review.review_attendance(session, scan)
                self.save.assert_not_called()

    def test_discard_then_failed_rescan_cannot_reuse_previous_matches(self):
        app = self.face_scan(({11: True, 22: True, 33: True}, [], 3))
        session = app.session_state["attendance_session"]
        old_scan = session.scan
        self.assertFalse(button(app, "Confirm & Save").disabled)
        button(app, "Discard").click().run()
        self.assertIsNone(session.scan)
        self.detect.return_value = ({}, [], 0)
        button(app, "Run Face Analysis").click().run()
        self.assertFalse(app.exception)
        self.assertNotEqual(session.scan.key, old_scan.key)
        self.assertFalse(session.is_current(app.session_state, old_scan))
        self.assert_blocked(app)

    def test_subject_change_drops_photos_and_both_kinds_of_review(self):
        for mode in ("face", "voice"):
            with self.subTest(mode=mode):
                app = self.face_scan(({11: True}, [], 1)) if mode == "face" else self.voice_scan({"11": 0.9})
                state = app.session_state
                original = state["attendance_session"]
                original.photos.append(Image.new("RGB", (16, 16)))
                state["review"] = None
                app.run()
                app.selectbox[0].select("English (E)").run()
                self.assertFalse(app.exception)
                current = state["attendance_session"]
                self.assertEqual(current.subject_id, 9)
                self.assertFalse(current.photos)
                self.assertIsNone(current.scan)
                self.assertTrue(button(app, "Run Face Analysis").disabled)
                app.selectbox[0].select("Math (M)").run()
                self.assertFalse(state["attendance_session"].photos)
                self.assertFalse(original.is_current(state, original.scan))
                self.save.assert_not_called()

    def test_teacher_change_and_relogin_invalidate_stale_dialogs(self):
        state = {"teacher_data": {"teacher_id": 42}, "login_type": "teacher"}
        original = attendance_for_subject(state, 8)
        original.photos.append("old photo")
        scan = original.start_scan()
        scan.rows = [{"Name": "Alex", "ID": 11, "Status": "Present"}]
        self.assertIs(attendance_for_subject(state, 8), original)
        state["teacher_data"] = {"teacher_id": 43}
        self.assertFalse(original.is_current(state, scan))
        self.assertFalse(attendance_for_subject(state, 8).photos)
        state["teacher_data"] = {"teacher_id": 42}
        current = attendance_for_subject(state, 8)
        self.assertIsNone(current.scan)
        with patch.object(self.review, "st", session_state=state) as ui:
            self.review.review_attendance(original, scan)
            ui.warning.assert_called_once()
            ui.data_editor.assert_not_called()
        self.save.assert_not_called()

    def test_role_change_removes_attendance_even_if_teacher_data_remains(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20)
        state = app.session_state
        state["teacher_data"] = {"teacher_id": 42}
        state["login_type"] = "student"
        previous = attendance_for_subject(state, 8)
        previous.photos.append("old photo")
        previous.start_scan().rows.append({"ID": 11, "Status": "Present"})
        with patch("dotenv.load_dotenv"), patch("src.screens.student_screen.student_screen"), \
                patch("src.components.help_chat.render_help_chat"):
            app.run()
        self.assertFalse(app.exception)
        self.assertNotIn("attendance_session", state)

    def test_logout_discards_photos_and_pending_results_even_for_same_teacher(self):
        app = AppTest.from_string("""
import streamlit as st
from src.screens.teacher_screen import teacher_dashboard
if st.session_state.get("teacher_data"):
    teacher_dashboard()
""", default_timeout=20)
        state = app.session_state
        state["login_type"] = "teacher"
        state["teacher_data"] = {"teacher_id": 42}
        app.run()
        original = state["attendance_session"]
        original.photos.append(Image.new("RGB", (16, 16)))
        original.start_scan().rows.append({"ID": 11, "Status": "Present"})
        button(app, "Logout").click().run()
        self.assertFalse(app.exception)
        self.assertNotIn("attendance_session", state)
        state["teacher_data"] = {"teacher_id": 42}
        app.run()
        self.assertFalse(state["attendance_session"].photos)
        self.assertIsNone(state["attendance_session"].scan)
        self.assertFalse(original.is_current(state, original.scan))


class SilentAudioTests(TestCase):
    def test_silence_before_and_after_voice_activity_detection_never_reaches_encoder(self):
        audio = Mock()
        audio.effects.split.return_value = [(0, 16000)]
        for samples, speech in ((np.zeros(16000), None), (np.ones(16000), np.array([])),
                                (np.ones(16000), np.zeros(16000))):
            audio.load.return_value = samples, 16000
            with self.subTest(length=len(samples)), patch.object(
                voice_pipeline, "_load_voice_dependencies", return_value=(audio, None, Mock(return_value=speech))
            ), patch.object(voice_pipeline, "load_voice_encoder") as encoder:
                with self.assertRaisesRegex(ValueError, "No usable speech"):
                    voice_pipeline.process_bulk_audio(b"RIFF", {"11": [1.0]})
                encoder.assert_not_called()
