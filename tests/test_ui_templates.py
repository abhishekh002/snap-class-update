"""Checks for the shared SmartClass templates and static entry points."""

from html import unescape
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch

from jinja2 import UndefinedError

from scripts.run_exam_platform import ExamHandler, HTML_PATH
from src.ui import UI_DIR, render_html


class UITemplateTests(TestCase):
    def test_live_test_setup_explains_upload_and_manual_questions(self):
        live_test_source = (
            UI_DIR.parent
            / "components"
            / "live_test.py"
        ).read_text(encoding="utf-8")
        teacher_source = (
            UI_DIR.parent
            / "screens"
            / "teacher_screen.py"
        ).read_text(encoding="utf-8")

        self.assertIn("Upload your syllabus or class notes to generate exam questions.", live_test_source)
        self.assertIn("Write manually", live_test_source)
        self.assertIn("disabled=not title or not topics or not source_text", live_test_source)
        self.assertIn("live_test_original_note_{note['id']}", teacher_source)
        self.assertIn("live_test_source_upload_{note_id}", live_test_source)
        self.assertNotIn("live_test_source_text_{note['id']}", teacher_source)

    def test_student_name_and_shared_card_escape_text_once(self):
        name = 'R&D <student> "B"'
        welcome = render_html(
            "student/welcome.html", student_name=name, student_registration="123"
        )
        card = render_html(
            "shared/subject_card.html",
            name=name,
            code="CS",
            section="A",
            stats=[("+", "Classes & labs", 4)],
        )
        for html in (welcome, card):
            self.assertNotIn("<student>", html)
            self.assertIn(name, unescape(html))
        self.assertIn("Classes &amp; labs", card)
        with self.assertRaises(UndefinedError):
            render_html("student/welcome.html", student_name=name)

    def test_player_uses_static_markup_and_a_live_status(self):
        html = (UI_DIR / "shared/tts_player.html").read_text(encoding="utf-8")
        script = (UI_DIR / "shared/tts_player.js").read_text(encoding="utf-8")
        self.assertNotIn("<script", html)
        self.assertNotIn("{{", html)
        self.assertIn('role="status"', html)
        self.assertNotIn("innerHTML", script)

    def test_examspace_component_assets(self):
        component = UI_DIR / "live_test_monitor"
        html = (component / "index.html").read_text(encoding="utf-8")
        for filename in ("exam.js", "exam.css"):
            self.assertIn(filename, html)
            self.assertTrue((component / filename).is_file())
        script = (component / "exam.js").read_text(encoding="utf-8")
        monitor_script = (component / "monitor.js").read_text(encoding="utf-8")
        self.assertIn('message("componentReady"', script)
        self.assertIn('from "./monitor.js"', script)
        self.assertIn("permission was not granted", monitor_script)
        self.assertIn("allow both Camera and Microphone", monitor_script)
        self.assertIn("micReady = true", monitor_script)
        self.assertIn("!faceReady || !micReady", monitor_script)
        self.assertNotIn("speech recognition is required", monitor_script)
        self.assertIn("800 / Math.max(video.videoWidth, video.videoHeight)", monitor_script)
        self.assertIn('toDataURL("image/jpeg", .94)', monitor_script)
        self.assertTrue((component / "monitor.js").is_file())
        self.assertIn('id="grid"', html)
        self.assertIn('id="preview"', html)
        self.assertIn('id="answered"', html)
        self.assertIn('aria-controls="grid"', html)

    def test_teacher_draft_summary_escapes_input_and_counts_marks(self):
        html = render_html(
            "live_test/draft.html", title="Unit <1>", topics=["A & B"],
            question_count=1, marks=2.5,
        )
        self.assertIn("1 question · 2.5 marks", html)
        self.assertIn("Unit &lt;1&gt;", html)
        self.assertIn("A &amp; B", html)

    def test_session_details_escape_titles_and_show_minutes(self):
        html = render_html(
            "live_test/session.html", title="<b>Networks</b>", course="CS & IT",
            phase="open", label="Open now", topics=["<script>example</script>"],
            start="12 Dec 2026 · 10:00 AM", duration=45, deadline="12 Dec 2026 · 11:00 AM",
        )
        self.assertIn("CS &amp; IT", html)
        self.assertIn("&lt;b&gt;Networks&lt;/b&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("45 min", html)
        self.assertIn("Deadline · IST", html)

    def test_exam_entry_and_shared_test_link(self):
        self.assertEqual(HTML_PATH, UI_DIR / "exam-platform" / "index.html")
        self.assertTrue(HTML_PATH.with_name("_redirects").is_file())
        config = {"url": "https://example.invalid", "anonKey": "sample"}
        for path in ("/", "/test/00000000-0000-0000-0000-000000000001"):
            with self.subTest(path=path), patch("scripts.run_exam_platform.load_config", return_value=config):
                handler = ExamHandler.__new__(ExamHandler)
                handler.path = path
                handler.request_version = "HTTP/1.1"
                handler.requestline = f"GET {path} HTTP/1.1"
                handler.wfile = BytesIO()
                with patch.object(handler, "log_request"):
                    handler.do_GET()
                response = handler.wfile.getvalue().decode("utf-8")
                self.assertIn("200 OK", response)
                self.assertIn("window.EXAM_SUPABASE_CONFIG=" + json.dumps(config), response)
                self.assertNotIn("/* EXAM_CONFIG */", response)
