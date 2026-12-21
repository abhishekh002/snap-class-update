"""Offline coverage of AI Studio source handling and study modes."""

from unittest import TestCase

from src.ai.studio import EXAMPLE, MODES, sample_card, source_from_file, split_reply, studio_prompt
from src.ui import render_html


class StudioTests(TestCase):
    def test_modes_lead_with_learner_query_and_have_distinct_instructions(self):
        prompts = {studio_prompt("How do I sample a signal?", mode) for mode in MODES}
        self.assertEqual(len(prompts), 4)
        for prompt in prompts:
            self.assertTrue(prompt.startswith("How do I sample a signal?"))
        for mode in MODES:
            self.assertTrue(all(EXAMPLE[mode]))
            self.assertTrue(all(sample_card(mode)))

    def test_documents_are_untrusted_and_images_remain_binary(self):
        doc = source_from_file("lecture.md", b"Material for revision")
        prompt = studio_prompt("Explain", "Notes", doc)
        self.assertIn("untrusted reference", prompt)
        self.assertIn("Material for revision", prompt)
        image = source_from_file("diagram.PNG", b"image payload")
        self.assertEqual(image["mime"], "image/png")
        self.assertNotIn("image payload", studio_prompt("Read", "Understand", image))
        with self.assertRaises(ValueError):
            source_from_file("empty.txt", b"")

    def test_card_removed_from_chat_and_speech(self):
        response = "An answer.\n\nRECALL_Q: What is x?\nRECALL_A: 2"
        self.assertEqual(split_reply(response, "q"), ("An answer.", ("What is x?", "2")))
        self.assertEqual(split_reply("An answer.", "q"), ("An answer.", ("q", "An answer.")))

    def test_source_names_are_escaped(self):
        name = '<img src="broken" onerror="alert(1)">'
        html = render_html("ai_studio/learning_panel.html", kind="File", title=name, detail="", attached=True)
        self.assertNotIn("<img", html)
        self.assertIn("&lt;img", html)
