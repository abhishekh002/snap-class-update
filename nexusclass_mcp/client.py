"""A small interactive MCP client for learners without a separate AI app."""

import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


SERVER = StdioServerParameters(
    command=sys.executable, args=["-I", "-B", str(Path(__file__).resolve().with_name("server.py"))]
)
SAMPLE = """Momentum is the product of mass and velocity.
Acceleration is the rate of change of velocity.
Velocity is the rate of change of displacement.
Kinetic energy is the energy of motion.
Power is the rate at which work is done."""


async def request(session, name, **arguments):
    result = await session.call_tool(name, arguments)
    if result.isError:
        raise ValueError(result.content[0].text)
    return result.structuredContent


def read_material():
    print("\nPaste your notes. Type /end on a new line to finish.")
    print("Press Enter on the first line for a sample physics lesson.")
    lines = []
    while True:
        line = input()
        if not lines and not line.strip():
            return SAMPLE
        if line.strip() == "/end":
            return "\n".join(lines)
        lines.append(line)


def show_notes(result):
    print("\nKEY TERMS   " + ", ".join(result["key_terms"]))
    for item in result["key_points"]:
        print(f'  [line {item["source_line"]}] {item["text"]}')


def take_quiz(result):
    correct = 0
    questions = result["questions"]
    for question, key in zip(questions, result["answer_key"]):
        print(f'\n{question["number"]}. {question["question"]}')
        choices = dict(zip("ABCD", question["options"]))
        for letter, term in choices.items():
            print(f"   {letter}) {term}")
        reply = input("Your answer > ").strip()
        answer = choices.get(reply.upper(), reply)
        if answer.casefold() == key["answer"].casefold():
            print("Correct.")
            correct += 1
        else:
            print(f'Correct answer   {key["answer"]}  [line {key["source_line"]}]')
    print(f"\nScore   {correct}/{len(questions)}")


def show_plan(result):
    for day in result["schedule"]:
        print(f'\nDAY {day["day"]}    ' + ", ".join(day["topics"]))
        for block in day["blocks"]:
            print(f'  {block["minutes"]:3} min   {block["task"]}  /  ' + ", ".join(block["topics"]))
    print(f'\nTotal study time   {result["total_minutes"]} minutes')


async def main():
    print("NEXUSCLASS   /   Study tools\nStarting the local MCP server...", flush=True)
    async with stdio_client(SERVER) as streams, ClientSession(*streams) as session:
        await session.initialize()
        material, seed = None, 0
        while True:
            print("\n[1] Study notes    [2] Practice quiz    [3] Study plan    [4] Change notes    [0] Exit")
            try:
                action = input("> ").strip()
                if action == "0":
                    return
                if action in ("1", "2", "4") and (not material or action == "4"):
                    material = read_material()
                    seed = 0
                if action in ("1", "4"):
                    show_notes(await request(session, "make_study_notes", text=material))
                elif action == "2":
                    take_quiz(await request(session, "create_quiz", text=material, seed=seed))
                    seed += 1
                elif action == "3":
                    topics = input("Topics separated by commas > ").split(",")
                    days = int(input("Days [7] > ") or 7)
                    minutes = int(input("Minutes per day [30] > ") or 30)
                    show_plan(await request(session, "create_study_plan", topics=topics,
                                            days=days, minutes_per_day=minutes))
            except ValueError as error:
                print(f"Check your input. {error}")
            except (EOFError, KeyboardInterrupt):
                return


if __name__ == "__main__":
    asyncio.run(main())
