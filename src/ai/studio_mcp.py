"""Run only the bundled, read-only Nexusclass MCP tools from AI Studio."""

import asyncio
import re
from threading import BoundedSemaphore

from nexusclass_mcp.limits import RequestWindow

from src.ai.document_reader import MAX_DOCUMENT_CHARS
from src.ai.studio_guides import TutorQuestion, echoes_prompt, notes_request


TOOLS = {"notes": "Study notes", "quiz": "Quiz", "plan": "Study plan"}
TIMEOUT_SECONDS = 30
_WORKERS = BoundedSemaphore(2)


class StudyError(ValueError):
    """Safe, locally written feedback for the learner."""


def reserve_request(state):
    window = state.setdefault("studio_mcp_window", RequestWindow(10))
    wait = window.retry_after()
    if wait:
        unit = "second" if wait == 1 else "seconds"
        raise StudyError(f"Study tools allow 10 requests per minute. Try again in {wait} {unit}.")


def settings(event):
    tool = event.get("tool")
    if not isinstance(tool, str) or tool not in TOOLS:
        raise StudyError("Choose a study tool.")
    options = {"tool": tool}
    limits = {"days": (1, 60, 7), "minutes": (10, 240, 30)} if tool == "plan" else {
        "count": (1, 20, 5 if tool == "quiz" else 6)
    }
    for field, (low, high, default) in limits.items():
        value = event.get(field, default)
        if type(value) is not int or not low <= value <= high:
            raise StudyError(f"Choose {field} between {low} and {high}.")
        options[field] = value
    return options


def arguments(options, text, source, seed=0):
    tool = options["tool"]
    if not isinstance(text, str) or len(text) > MAX_DOCUMENT_CHARS:
        raise StudyError(f"Use up to {MAX_DOCUMENT_CHARS:,} characters of study material.")
    if tool == "plan":
        topics = [t.strip() for t in re.split(r"[,\n;]", text) if t.strip()]
        if not 1 <= len(topics) <= 40 or any(len(t) > 120 for t in topics):
            raise StudyError("Enter 1–40 short topics separated by commas or new lines.")
        if len(set(t.casefold() for t in topics)) > options["days"] * (options["minutes"] // 10):
            raise StudyError("Add more days or minutes to allow ten minutes per topic.")
        return "create_study_plan", {
            "topics": topics, "days": options["days"], "minutes_per_day": options["minutes"],
        }
    if source:
        if source.get("image") or not source.get("text"):
            raise StudyError("MCP needs readable text. Attach a text document or paste your notes.")
        text = source["text"]
    if not isinstance(text, str) or len(text) > MAX_DOCUMENT_CHARS or not text.strip():
        raise StudyError(f"Provide up to {MAX_DOCUMENT_CHARS:,} characters of study material.")
    if tool == "notes":
        return "make_study_notes", {"text": text, "max_points": options["count"]}
    if tool == "quiz":
        return "create_quiz", {"text": text, "count": options["count"], "seed": seed}
    raise StudyError("Choose a study tool.")


async def _call(name, params):
    from nexusclass_mcp.client import study_session

    async with study_session() as session:
        response = await session.call_tool(name, params)
    if response.isError or not response.structuredContent:
        raise StudyError("Include full sentences or definitions in your notes and try again.")
    return response.structuredContent


def plain_text(value):
    # Course text may contain Markdown, including remote image links.
    return re.sub(r"([\\\x60*_{}\[\]<>#$|~])", r"\\\1", " ".join(value.split()))


def format_result(tool, result):
    lines = []
    key = []
    if tool == "notes" and result.get("guide"):
        lines = ["### " + result["guide"], result["intro"]]
        for number, (title, task, code) in enumerate(result["steps"], 1):
            lines.extend([f"**{number}. {title}**", task])
            if code:
                lines.append(f"~~~python\n{code}\n~~~")
    elif tool == "notes":
        terms = " · ".join(plain_text(term) for term in result["key_terms"])
        lines = ["### Study notes"]
        if terms:
            lines.append(f"**Key terms**  {terms}")
        for item in result["key_points"]:
            lines.append(f"- {plain_text(item['text'])}  *(line {item['source_line']})*")
    elif tool == "quiz":
        lines = ["### Practice quiz"]
        for item, answer in zip(result["questions"], result["answer_key"], strict=True):
            choices = item["options"]
            lines.append(f"**{item['number']}.** {plain_text(item['question'])}")
            if choices:
                lines.append("  \n".join(f"{letter}) {plain_text(value)}" for letter, value in zip("ABCD", choices)))
            expected = answer["answer"]
            letter = "ABCD"[choices.index(expected)] + ") " if choices else ""
            key.append(f"**{item['number']}.** {letter}{plain_text(expected)}  *(line {answer['source_line']})*")
    elif tool == "plan":
        days = len(result["schedule"])
        unit = "day" if days == 1 else "days"
        lines = ["### Study plan", f"{days} {unit} · {result['total_minutes']} minutes total"]
        for day in result["schedule"]:
            lines.append(f"**Day {day['day']}**")
            lines.append("\n".join(
                f"- {block['minutes']} min · {block['task']} — {', '.join(map(plain_text, block['topics']))}"
                for block in day["blocks"]
            ))
    return "\n\n".join(lines), "\n\n".join(key) or None


def generate(options, text, source, seed=0):
    name, params = arguments(options, text, source, seed)
    typed_notes = options["tool"] == "notes" and not source
    if typed_notes:
        guide = notes_request(text)
        if guide:
            return guide
    if not _WORKERS.acquire(blocking=False):
        raise StudyError("Study tools are busy. Wait a few seconds and retry your question.")
    try:
        result = asyncio.run(asyncio.wait_for(_call(name, params), timeout=TIMEOUT_SECONDS))
    except TimeoutError:
        raise StudyError(
            f"Study tools took longer than {TIMEOUT_SECONDS} seconds. Retry or use a shorter lesson."
        ) from None
    except StudyError:
        raise
    except Exception:
        raise StudyError("Study tools are temporarily unavailable. Please retry in a moment.") from None
    finally:
        _WORKERS.release()
    if typed_notes and echoes_prompt(text, result):
        raise TutorQuestion("The only point is the original text. Choose how to use it.")
    return result


def run(options, text, source, seed=0):
    return format_result(options["tool"], generate(options, text, source, seed))
