"""Small, session-local help panel shared by the classroom screens."""

import asyncio
import logging
import re

import streamlit as st

from src.ai.gemini import chat_reply
from src.ui import read_asset


WALKTHROUGH_URL = "https://www.youtube.com/watch?v=3TwQtB3KcM4"
HELP_INSTRUCTIONS = """You are Nexusclass Help, a classroom assistant in a small chat window.
Identify yourself as Nexusclass Help. Do not mention the underlying model or provider by name.
Answer the actual question directly in the user's language. Interpret typos and corrections
using the conversation. Use plain text, usually 1 to 3 short sentences. Ask a brief question
if the request is unclear. You cannot access personal records or change anyone's account.
If someone asks about cheating or evading exam rules, explain that cheating is not allowed
and offer help preparing instead. Never provide instructions for evading exam controls.
Distinguish questions about rules from requests to start a test.

Use these app details only when relevant.
- Snap-Class, Snap Class, SnapClass and Nexusclass all refer to this classroom app.
  For a general question about the app, explain what it does and where to start.
  On the home page, Open Student Space leads to attendance, notes and published marks.
  Open Teacher Space leads to class management, attendance and grading.
  Open AI Studio is for study help. Only give test instructions when asked about tests.
- Attendance capture in Teacher Space uses Take Attendance, a subject, Add Photos,
  Run Face Analysis, review, then Confirm & Save. Attendance Records shows past sessions.
  Students check attendance in Enrolled Subjects.
- Students use Take Exam or Live Tests, read the instructions, then choose Start live test.
  Exams require screen sharing, camera and microphone access. Teachers can choose Create
  standalone test in Live Tests or create a Live Test from Course Notes.
- In Student Space, open Course Notes for files shared by teachers. Study Buddy Matcher
  is directly below Course Notes. Select a subject to find classmates and start a challenge.
  The Grade Impact Simulator is under Enrolled Subjects. Voice profile is in Settings.
  AI Studio offers Understand, Notes, Plan and Practice and accepts files under Study Material.
- To join Telegram alerts, sign in to Student Space or Teacher Space. Select Telegram Alerts
  below your name on the dashboard or at the top of this chat. Choose Connect Telegram, then Open Telegram
  and tap Start. Keep the dialog open until it says Telegram connected. The personal link
  expires after five minutes. Students get alerts for new live tests in enrolled subjects.
  Teachers get alerts for tests they publish. Select Disconnect Telegram in the same
  dialog to stop them. Never give a public join link or ask for a token or chat ID.
- For a video guide, include the exact marker [WALKTHROUGH] after your answer. The app
  will insert the tutorial link. Do not invent links, actions, or features."""
_CHAT = st.components.v2.component(
    "nexusclass_help",
    html=read_asset("shared/help_chat.html"),
    css=read_asset("shared/help_chat.css"),
    js=read_asset("shared/help_chat.js"),
)


def _guide(question: str, role: str | None) -> dict:
    """Answer the advertised help topics even when AI is unavailable."""
    text = question.lower()
    words = set(re.findall(r"[a-z]+", text))
    # Check the intent before broad topics like "exam", even on a short follow-up.
    if re.search(r"\bcheat[\s-]*sheets?\b", text):
        return {"answer": "Use a reference sheet during an exam only if your teacher allows it. "
                "For revision beforehand, choose Notes in AI Studio to summarize your material."}
    if (re.search(r"\b(?:cheat|chaet)(?:s|ed|ing)?\b", text)
            or (words & {"bypass", "evade", "disable"} and words & {"proctoring", "monitoring"})):
        if words & {"prevent", "detect", "deter"}:
            return {"answer": "Live tests use identity checks, camera and microphone access, and "
                    "screen sharing. Review the test instructions and allowed resources before starting."}
        return {"answer": "No. Cheating isn’t allowed. Use only the resources your teacher permits. "
                "To prepare, open AI Studio and choose Practice for a quiz on your topic."}
    if "telegram" in words:
        space = {"student": "Student Space", "teacher": "Teacher Space"}.get(
            role, "Student Space or Teacher Space"
        )
        if words & {"stop", "disconnect", "unlink", "disable", "unsubscribe"}:
            return {"answer": f"In {space}, open Telegram Alerts and select Disconnect Telegram."}
        return {"answer": f"Sign in to {space}. Select Telegram Alerts below your name on the dashboard "
                "or at the top of this chat, "
                "then Connect Telegram and Open Telegram. Tap Start within five minutes and keep "
                "the dialog open until it says Telegram connected."}
    if words & {"tutorial", "tutorials", "video", "videos", "walkthrough", "guide", "guides"}:
        return {"answer": "Watch the classroom walkthrough to see how Nexusclass works.",
                "video": WALKTHROUGH_URL}
    if words & {"attendance", "capture", "photos", "photo", "roll"}:
        if words & {"check", "view", "see", "records", "percentage", "history"}:
            return {"answer": "Students can check attendance under Enrolled Subjects. "
                    "Teachers can open Attendance Records to review saved sessions."}
        return {"answer": "In Teacher Space, open Take Attendance, choose a subject and select "
                "Add Photos. Run Face Analysis, review the matches, then select Confirm & Save."}
    if words & {"test", "tests", "exam", "exams", "examspace"}:
        if words & {"create", "schedule", "teacher", "publish", "manage"} or (
            role == "teacher" and not words & {"join", "take", "start", "student"}
        ):
            return {"answer": "In Teacher Space, open Live Tests and choose Create standalone test. "
                    "Upload your syllabus or class notes, enter a title and topics, then select Generate questions. "
                    "Review the questions and set the schedule before publishing. "
                    "You can also select Live Test beside a file in Course Notes."}
        return {"answer": "Choose Take Exam on the home page or open Live Tests in Student Space. "
                "When the test opens, read the instructions, check the box and select Start live test."}
    if words & {"buddy", "buddies", "classmates"} or "study partner" in text:
        return {"answer": "In Student Space, open Study Buddy Matcher below Course Notes. "
                "Choose a subject to see your classmates and generate a study challenge."}
    if words & {"notes", "note", "slides", "materials", "pdf"}:
        return {"answer": "Teachers share files in Course Notes. In Student Space, select Course Notes "
                "below Live Tests. For a summary, open AI Studio, choose Notes and attach the file."}
    if words & {"studio", "flashcards", "practice", "revision"}:
        return {"answer": "Open AI Studio, choose Understand, Notes, Plan or Practice, then type "
                "your question. You can attach a file under Study Material."}
    if re.search(r"\b(?:snap|nexus)[\s-]*class\b", text):
        name = "Snap-Class (Nexusclass)" if "snap" in text else "Nexusclass"
        return {"answer": f"{name} is a classroom app. Choose Open Student Space to check attendance, "
                "read notes and see published marks. Choose Open Teacher Space to manage classes and grade work."}
    if words and words <= {"hi", "hello", "hey", "help", "there", "please"}:
        return {"answer": "Hi! I can help with attendance, live tests, Telegram alerts, course notes "
                "and video guides. What would you like to do?"}
    return {"answer": "I couldn’t get a live answer to that question. You can ask about attendance, "
            "live tests, course notes, Telegram alerts or video guides here."}


def _chat_status(error: Exception) -> str:
    code = getattr(error, "code", None)
    if isinstance(error, TimeoutError) or code in (408, 504):
        return "Live chat timed out"
    if code == 429:
        return "Live chat limit reached. Try again later."
    if code == 404:
        return "Live chat model unavailable"
    if code in (500, 502, 503):
        return "Live chat is busy"
    return "Live chat unavailable"


def _respond() -> None:
    state = st.session_state
    question = state.nexus_help.get("question")
    if not isinstance(question, str) or not question.strip():
        return
    question = question.strip()[:1000]
    role = state.get("login_type")
    turns = _conversation()
    instruction = HELP_INSTRUCTIONS
    if role in ("teacher", "student"):
        instruction += f"\nThe current space is {role}."
    try:
        reply = asyncio.run(chat_reply(question, turns, instruction))
        answer = reply.replace("[WALKTHROUGH]", "").strip()
        result = {"via": "online", "answer": answer or "Here’s the classroom walkthrough."}
        if "[WALKTHROUGH]" in reply:
            result["video"] = WALKTHROUGH_URL
    except Exception as error:
        logging.getLogger(__name__).warning(
            "Help chat unavailable (%s, status %s)", type(error).__name__, getattr(error, "code", None)
        )
        result = {"via": "offline", "status": _chat_status(error), **_guide(question, role)}
    # Retrying the last failed question updates its bubble in place.
    if turns and turns[-1].get("via") == "offline" and turns[-1]["question"] == question:
        turns.pop()
    turns.append({"question": question, **result})
    del turns[:-12]


def _conversation() -> list[dict]:
    state = st.session_state
    role = state.get("login_type")
    profile = state.get(f"{role}_data") or {}
    owner = (role, profile.get(f"{role}_id") or profile.get("id"))
    if state.get("help_owner") != owner:
        state.update(help_owner=owner, help_turns=[])
    return state.help_turns


@st.fragment
def render_help_chat() -> None:
    event = _CHAT(
        key="nexus_help", height="content", data={"turns": _conversation()},
        on_question_change=_respond, on_telegram_change=lambda: None,
    )
    if event.telegram:
        from src.components.dialog_telegram import telegram_alerts_dialog

        telegram_alerts_dialog()
