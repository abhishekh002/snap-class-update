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
        self.assertIn('message("componentReady"', script)
        self.assertIn('from "./monitor.js"', script)
        self.assertTrue((component / "monitor.js").is_file())
        self.assertIn('id="grid"', html)
        self.assertIn('id="preview"', html)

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
