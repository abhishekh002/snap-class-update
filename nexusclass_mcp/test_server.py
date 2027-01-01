"""Exercise the actual MCP server subprocess, including its published schemas."""

import asyncio
import unittest

from mcp import ClientSession
from mcp.client.stdio import stdio_client

from client import SAMPLE, SERVER, request
from study import notes, plan, quiz


class OfflineTools(unittest.TestCase):
    def test_question_headings_are_never_returned_as_definitions(self):
        with self.assertRaises(ValueError):
            notes("what is python", 5)
        lesson = "What is momentum?\nMomentum is mass times velocity."
        result = notes(lesson, 5)
        self.assertEqual(result["key_terms"], ["Momentum"])
        self.assertEqual(result["key_points"], [{"text": "Momentum is mass times velocity.", "source_line": 2}])
        self.assertEqual(len(quiz(lesson, 5, 0)["questions"]), 1)

    def test_notes_preserve_line_numbers_and_ignore_repetition(self):
        text = "\n# Circuits\n- **Current** is the flow of charge.\nCurrent is the flow of charge.\nVoltage is potential difference."
        result = notes(text, 5)
        self.assertEqual(result["key_terms"], ["Current", "Voltage"])
        self.assertEqual([item["source_line"] for item in result["key_points"]], [3, 5])
        self.assertEqual(len(notes(text, 1)["key_points"]), 1)

    def test_multiple_choice_answer_matches_source(self):
        result = quiz(SAMPLE, 10, 123)
        self.assertEqual(result, quiz(SAMPLE, 10, 123))
        self.assertEqual(len(result["questions"]), 5)
        for item, answer in zip(result["questions"], result["answer_key"], strict=True):
            self.assertEqual(item["number"], answer["number"])
            self.assertEqual(len(set(item["options"])), 4)
            self.assertIn(answer["answer"], item["options"])
            line = SAMPLE.splitlines()[answer["source_line"] - 1]
            self.assertEqual(item["question"].replace("____", answer["answer"]), line)

    def test_short_text_does_not_invent_extra_questions(self):
        result = quiz("Gravity attracts objects with mass.", 6, 0)
        self.assertEqual(len(result["questions"]), 1)
        self.assertFalse(result["questions"][0]["options"])
        self.assertIn("____", result["questions"][0]["question"])
        with self.assertRaises(ValueError):
            quiz("# Heading only", 1, 0)

    def test_each_term_has_one_question(self):
        result = quiz("Force: A push or pull.\nForce: A vector quantity.", 4, 0)
        self.assertEqual(len(result["questions"]), 1)
        self.assertEqual(result["answer_key"][0]["answer"], "Force")
        self.assertIn("A push or pull", result["questions"][0]["question"])

    def test_schedule_covers_topics_and_respects_minutes(self):
        for days, budget in [(1, 30), (3, 10), (8, 37), (60, 240)]:
            result = plan(["Optics", "optics", "Waves", "Light"], days, budget)
            self.assertEqual(result["total_minutes"], budget * days)
            self.assertEqual(len(result["schedule"]), days)
            seen = set()
            for day in result["schedule"]:
                seen.update(day["topics"])
                self.assertTrue(all(block["minutes"] > 0 for block in day["blocks"]))
                self.assertEqual(sum(block["minutes"] for block in day["blocks"]), budget)
            self.assertEqual(seen, {"Optics", "Waves", "Light"})
        with self.assertRaises(ValueError):
            plan(["Optics", "Waves"], 1, 10)


class RealConnection(unittest.TestCase):
    def test_handshake_tools_validation_and_prompt(self):
        asyncio.run(asyncio.wait_for(self.exercise(), timeout=45))

    async def exercise(self):
        async with stdio_client(SERVER) as streams, ClientSession(*streams) as session:
            hello = await session.initialize()
            self.assertEqual(hello.serverInfo.name, "Nexusclass")
            tools = (await session.list_tools()).tools
            self.assertEqual({t.name for t in tools}, {"make_study_notes", "create_quiz", "create_study_plan"})
            for tool in tools:
                self.assertTrue(tool.annotations.readOnlyHint)
                self.assertFalse(tool.annotations.openWorldHint)
                self.assertTrue(tool.outputSchema)
            for name, args in [
                ("make_study_notes", {"text": "  "}),
                ("make_study_notes", {"text": "A" * 30001}),
                ("create_quiz", {"text": SAMPLE, "count": 0}),
                ("create_study_plan", {"topics": [], "days": 7}),
                ("create_study_plan", {"topics": ["Waves"], "minutes_per_day": 0}),
            ]:
                self.assertTrue((await session.call_tool(name, args)).isError)
            result = await request(session, "make_study_notes", text="\n" + SAMPLE, max_points=5)
            self.assertEqual(result["key_points"][0]["source_line"], 2)
            result = await request(session, "create_quiz", text=SAMPLE, count=3)
            self.assertEqual(len(result["answer_key"]), 3)
            result = await request(session, "create_study_plan", topics=["Waves"], days=4)
            self.assertEqual(result["total_minutes"], 120)
            prompt = await session.get_prompt("studio_lesson", {"mode": "Practice", "topic": "Gravity"})
            self.assertIn("Gravity", prompt.messages[0].content.text)


if __name__ == "__main__":
    unittest.main()
