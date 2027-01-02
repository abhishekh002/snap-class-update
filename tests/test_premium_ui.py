"""Portal checks with in-memory photos and synthetic course records."""

import importlib
from io import BytesIO
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from src.ui import render_html


class PortalTests(TestCase):
    @classmethod
    def setUpClass(cls):
        config = SimpleNamespace(supabase=Mock(), get_supabase_admin_client=Mock())
        cls.enterClassContext(patch.dict(sys.modules, {
            "src.database.config": config,
            "src.pipelines.face_pipeline": Mock(),
        }))
        cls.screen = importlib.import_module("src.screens.student_screen")

    def setUp(self):
        self.ui = self.enterContext(patch.object(self.screen, "st"))
        self.ui.button.return_value = False

    def test_courses_count_attendance_by_class_and_skip_unenrolled_subjects(self):
        courses = [{"subjects": {"subject_id": i, "name": f"Course {i}", "subject_code": f"C{i}"}}
                   for i in (1, 2, 3)]
        self.ui.expander.return_value.open = True
        logs = [{"subject_id": "1", "is_present": i < 3} for i in range(4)]
        logs.extend([{"subject_id": 2, "is_present": False}, {"subject_id": 4, "is_present": True}])
        with patch.multiple(
            self.screen,
            get_students_subjects=Mock(return_value=courses),
            get_student_attendance=Mock(return_value=logs),
            get_notes_for_student=Mock(return_value=[]),
            get_student_dashboard_assessments=Mock(return_value=[]),
        ), patch.object(self.screen, "show_html") as show, \
                patch.object(self.screen, "render_gpa_forecaster") as forecast:
            self.screen._enrolled_subjects(11)
        stats, = forecast.call_args.args
        self.assertEqual([(s["total"], s["attended"]) for s in stats], [(4, 3), (1, 0), (0, 0)])
        summary, *cards = show.call_args_list
        self.assertEqual(dict(summary.kwargs["metrics"])["Overall attendance"], "60.0%")
        self.assertEqual([card.kwargs["below_minimum"] for card in cards], [False, True, False])
        self.assertEqual(dict(cards[-1].kwargs["metrics"])["Attendance"], "—")

    def test_student_sidebar_opens_notes_then_buddy_without_loading_attendance(self):
        state = {"student_data": {"student_id": 11}, "student_dashboard_section_11": "course_notes"}
        self.ui.session_state = state
        subject = {"name": "Math", "subject_id": 1}
        with patch.multiple(
            self.screen, show_html=Mock(), render_footer=Mock(), dashboard_telegram_button=Mock(),
            get_notes_for_student=Mock(return_value=[]), get_student_attendance=Mock(),
            get_students_subjects=Mock(return_value=[{"subjects": subject}]),
            render_study_buddy_matcher=Mock(),
        ):
            self.screen.student_dashboard()
            nav = [call for call in self.ui.button.call_args_list
                   if call.kwargs.get("key", "").startswith("student_nav_")]
            self.assertEqual([call.args[0] for call in nav], [
                "Enrolled Subjects", "Assessments", "Live Tests", "Course Notes",
                "Study Buddy Matcher", "Settings",
            ])
            self.assertEqual(nav[3].kwargs["type"], "primary")
            self.screen.get_students_subjects.assert_not_called()
            self.ui.info.assert_called_once_with("No study notes have been uploaded yet for your enrolled subjects.")
            buddy = nav[4].kwargs
            buddy["on_click"](**buddy["kwargs"])
            self.screen.student_dashboard()
            self.screen.render_study_buddy_matcher.assert_called_once_with([subject], 11)
            self.screen.get_notes_for_student.assert_called_once_with(11)
            self.screen.get_student_attendance.assert_not_called()

    def test_buddy_without_enrollment_explains_next_step(self):
        with patch.object(self.screen, "get_students_subjects", return_value=[]), \
                patch.object(self.screen, "render_study_buddy_matcher") as render:
            self.screen._student_dashboard_sections(11, "study_buddy")
        render.assert_not_called()
        self.ui.info.assert_called_once_with("Enroll in a subject to find study partners.")

    def test_profile_escapes_student_data(self):
        html = render_html("student/profile.html", student={"name": "<em>Student</em>", "registration_number": "A&B"})
        self.assertIn("&lt;em&gt;Student&lt;/em&gt;", html)
        self.assertIn("A&amp;B", html)

    def test_face_update_rejects_incorrect_or_multiple_faces(self):
        photo = BytesIO()
        Image.new("RGB", (32, 32)).save(photo, "PNG")
        for matches, count in (({}, 0), ({23: True}, 1), ({11: True}, 2)):
            with self.subTest(matches=matches, count=count), patch.object(
                self.screen, "predict_attendance", return_value=(matches, [], count)
            ), patch.object(self.screen, "update_student_face_embedding") as save:
                self.screen._update_face({"student_id": 11}, photo)
                save.assert_not_called()

    def test_face_update_saves_only_verified_student_and_refreshes_classifier(self):
        photo = BytesIO()
        Image.new("RGB", (32, 32)).save(photo, "PNG")
        embedding = np.full(128, 0.1)
        self.ui.session_state.student_data = {"student_id": 11}
        with patch.multiple(
            self.screen,
            predict_attendance=Mock(return_value=({"11": True}, [], 1)),
            get_face_embeddings=Mock(return_value=[embedding]),
        ), patch.object(self.screen, "update_student_face_embedding", return_value=True) as save, \
                patch.object(self.screen, "train_classifier") as refresh:
            self.screen._update_face(self.ui.session_state.student_data, photo)
        save.assert_called_once_with(11, embedding.tolist())
        refresh.assert_called_once_with()
        self.assertEqual(self.ui.session_state.student_data["face_embedding"], embedding.tolist())
