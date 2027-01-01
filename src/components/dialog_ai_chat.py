import logging
from functools import partial
from textwrap import shorten

import streamlit as st
from google.genai.errors import APIError

from src.ai import studio_mcp
from src.ai.studio_guides import TutorQuestion, echoes_prompt
from src.ai.agent import ask_snapclass_ai
from src.components.markdown_utils import sanitize_mermaid_blocks
from src.components.dialog_telegram import telegram_alerts_dialog
from src.components.studio_session import StudioSession
from src.components.studio_downloads import download_dialog
from src.components.tts_player import render_tts_player
from src.ai.studio import (
    EXAMPLE, FILE_TYPES, MAX_UPLOAD_MB, MODES, sample_card, source_from_file,
    split_reply, studio_prompt,
)
from src.database.notes_db import get_note_download, get_notes_for_student, get_notes_for_teacher
from src.ui import UI_DIR, midnight, read_asset, render_html, show_html

logger = logging.getLogger(__name__)

_CONTROLS = st.components.v2.component(
    "snapclass_studio_controls", js=read_asset("ai_studio/controls.js"), isolate_styles=False,
)


def _change_mcp_tool(composer_key, tool):
    """Apply the selection before Streamlit renders the next composer."""
    studio = st.session_state.get("studio_session")
    if not studio or composer_key != "studio_composer_" + studio.current.key:
        return
    chat = studio.current
    if not tool and chat.mcp_tool:
        attached = st.session_state.get("studio_upload") or st.session_state.get("studio_note")
        _reset_source()
        if attached:
            st.toast("Attachment removed when leaving MCP.")
    chat.mcp_tool = tool


def _controls(kind, key, **data):
    callbacks = {}
    if kind == "composer":
        for tool in ("", *studio_mcp.TOOLS):
            callbacks[f"on_mcp_{tool or 'off'}_change"] = partial(_change_mcp_tool, key, tool)
    return _CONTROLS(
        key=key, height="content", data={"kind": kind, **data}, on_action_change=lambda: None,
        **callbacks,
    ).action or {}


def _request_ai_response(
    message: str,
    conversation_history: list[dict] | None = None,
    image_bytes: bytes | None = None,
    image_mime_type: str | None = None,
):
    try:
        return ask_snapclass_ai(
            message,
            conversation_history,
            image_bytes=image_bytes,
            image_mime_type=image_mime_type,
        )
    except RuntimeError:
        st.session_state.studio_error = "AI Studio is unavailable. Please ask your administrator to check the configuration."
    except APIError as error:
        status_code = getattr(error, "code", None)
        logger.warning("Gemini tutor request failed with HTTP status %s", status_code)
        if status_code in {401, 403}:
            st.session_state.studio_error = (
                "AI Studio can’t connect. Ask your administrator to check the AI service key and permissions. "
                "Your question is still here."
            )
        elif status_code == 429:
            st.session_state.studio_error = "AI Studio has reached its usage limit. Please try again later."
        elif status_code in {500, 502, 503, 504}:
            st.session_state.studio_error = "AI Studio is busy. Your question is still here. Please try again shortly."
        else:
            st.session_state.studio_error = "AI Studio couldn’t answer this request. Please try again."
    except Exception as error:
        logger.warning("Unexpected tutor failure (%s)", type(error).__name__)
        st.session_state.studio_error = "I couldn’t get a response just now. Please try again."
    return None


def open_ai_learning_dialog(audience: str = None):
    """Navigate to the full-page SmartClass AI workspace."""
    st.session_state["smartclass_page"] = "ai"
    st.session_state.pop("smartclass_ai_initial_prompt", None)
    _set_ai_profile(audience)
    st.rerun()


def open_ai_chat_dialog(initial_prompt: str, audience: str = None):
    """Navigate to AI with a contextual prompt, such as a course note."""
    st.session_state["smartclass_page"] = "ai"
    st.session_state["smartclass_ai_initial_prompt"] = initial_prompt
    _set_ai_profile(audience)
    st.rerun()


def _set_ai_profile(audience: str = None):
    role = audience or st.session_state.get("login_type") or st.session_state.get("user_role")
    profile_key = "student_data" if role == "student" else "teacher_data" if role == "teacher" else None
    profile = (st.session_state.get(profile_key) or {}) if profile_key else {}
    st.session_state["smartclass_ai_audience"] = role
    st.session_state["smartclass_ai_name"] = str(profile.get("name") or "").strip()


def _leave(destination=None):
    state = st.session_state
    state.pop("smartclass_page", None)
    state.pop("smartclass_ai_initial_prompt", None)
    _reset_source()
    if destination == "exam":
        role = state.get("login_type") or "student"
        state.update(login_type=role, home_exam_role=role)
    elif destination in ("student", "teacher"):
        state["login_type"] = destination
    if state.get("login_type") == "teacher" and not state.get("teacher_data"):
        state["teacher_login_type"] = "login"


def _reset_source():
    st.session_state.pop("studio_note", None)
    st.session_state.pop("studio_upload", None)
    st.session_state.studio_flipped = False
    st.session_state["studio_file_version"] = st.session_state.get("studio_file_version", 0) + 1


@st.dialog("Switch spaces")
def _switch_space():
    st.write("Return to your dashboard and sign out before switching to another role.")
    st.button("Return to dashboard", on_click=_leave, type="primary")


@st.dialog("Choose a course note")
def _choose_note(role):
    profile = st.session_state.get(f"{role}_data") or {}
    try:
        if role == "student":
            notes = get_notes_for_student(profile["student_id"])
        elif role == "teacher":
            notes = get_notes_for_teacher(profile.get("teacher_id") or profile["id"])
        else:
            return
    except Exception as error:
        logger.warning("Course notes unavailable (%s)", type(error).__name__)
        st.error("Course notes could not load. Try again or attach a file.")
        return
    if not notes:
        st.info("No course notes are available for this account yet.")
        return
    note = st.selectbox(
        "Available notes", notes,
        format_func=lambda n: f"{n.get('subject_name') or 'Course'} · {n.get('title') or 'Untitled'}",
    )
    if st.button("Use this note", type="primary"):
        try:
            document = get_note_download(note)
            description = (note.get("description") or "").strip()
            if document:
                data, name = document
                source = source_from_file(name, data, description)
            elif description:
                source = {"text": description}
            else:
                st.warning("This note has no readable material. Choose another note.")
                return
        except ValueError as error:
            st.error(str(error))
            return
        except Exception as error:
            logger.warning("Note attachment unavailable (%s)", type(error).__name__)
            st.error("The attached file could not be opened. Choose another note or upload a copy.")
            return
        _reset_source()
        st.session_state.studio_note = {
            **source, "title": note.get("title") or "Course note",
            "course": note.get("subject_name") or "Course note",
        }
        st.rerun()


@st.dialog("Studio tools")
def _studio_tools(role, source, studio):
    if studio.current.mcp_tool:
        st.caption("MCP is on. Choose a tool in the message box. Switch MCP off to ask the online tutor.")
        actions = []
    elif source:
        st.caption("Suggested actions")
        actions = [("Understand", "Explain the key ideas"), ("Notes", "Make concise study notes"),
                   ("Practice", "Generate 5 practice MCQs")]
    else:
        st.caption("Suggested actions")
        topic = "this topic" if studio.current.messages else "gradient descent"
        actions = [("Understand", f"Explain {topic} intuitively"), ("Plan", "Build a 3-day revision plan"),
                   ("Practice", "Generate 5 practice MCQs")]
    for mode, prompt in actions:
        if st.button(prompt, key=f"studio_suggest_{mode}", width="stretch",
                     disabled=bool(source and source.get("error"))):
            task = prompt
            if not studio.current.messages and not source:
                task += " The example topic is gradient descent."
            studio.current.mode = mode
            _queue(studio.current.question(prompt, source, task=task))
    st.caption("Navigation")
    for target, label in (("student", "Student Space"), ("teacher", "Teacher Space"), ("exam", "ExamSpace")):
        if st.button(label, key=f"studio_to_{target}", width="stretch"):
            if role and target not in (role, "exam") and st.session_state.get(f"{role}_data"):
                st.session_state.studio_dialog = "switch"
            else:
                _leave(target)
            st.rerun()
    for target, label in (("example", "View example"), ("alerts", "Telegram Alerts"), ("walk", "Walkthrough")):
        if st.button(label, key=f"studio_{target}", width="stretch"):
            st.session_state.studio_dialog = target
            st.rerun()
    if studio.current.messages and st.button("Clear chat", icon=":material/delete_sweep:", width="stretch"):
        studio.clear()
        st.session_state.studio_flipped = False
        st.rerun()


def _attach_upload(widget_key):
    """Keep one active source and leave the drop zone available for a replacement."""
    file = st.session_state.get(widget_key)
    if file is None:
        return
    _reset_source()
    try:
        source = source_from_file(file.name, file.getvalue())
    except Exception as error:
        logger.warning("Studio file extraction failed (%s)", type(error).__name__)
        message = str(error) if isinstance(error, ValueError) else "Could not read this file. Try another."
        source = {"title": file.name, "error": message}
    st.session_state.studio_upload = source


@st.dialog("Upload study material", on_dismiss="rerun")
def _source_panel(role):
    state = st.session_state
    with st.container(key="studio_sources"):
        show_html("ai_studio/content_label.html", formats=", ".join(t.upper() for t in FILE_TYPES[:-1]),
                  last_format=FILE_TYPES[-1].upper(), limit=MAX_UPLOAD_MB)
        widget_key = f"studio_file_{state.get('studio_file_version', 0)}"
        st.file_uploader(
            "Drop file or browse", type=FILE_TYPES, max_upload_size=MAX_UPLOAD_MB,
            key=widget_key, on_change=_attach_upload, args=(widget_key,), label_visibility="collapsed",
        )
        source = state.get("studio_upload") or state.get("studio_note")
        if source and "error" in source:
            st.error(source["error"])
        if source:
            with st.container(key="studio_attachment", horizontal=True, vertical_alignment="center", wrap=False):
                st.html(render_html("ai_studio/learning_panel.html", title=source["title"]))
                st.button("Remove", key="studio_remove", on_click=_reset_source)
            if st.button("Done", type="primary", disabled=bool(source.get("error"))):
                st.rerun()
        if role in ("teacher", "student") and state.get(f"{role}_data"):
            if st.button("Choose a course note", icon=":material/menu_book:", width="stretch"):
                state.studio_dialog = "course"
                st.rerun()


@st.dialog("Saved notes", width="large")
def _notes(studio):
    st.caption("Notes stay in this session. Download a copy before leaving.")
    if not studio.notes:
        st.write("Use the note icon under an answer to save it here.")
    for key, note in reversed(studio.notes.items()):
        with st.container(border=True):
            st.markdown(sanitize_mermaid_blocks(note))
            with st.container(horizontal=True):
                st.download_button("Download", note, file_name="study-note.md", mime="text/markdown",
                                   key="download_" + key, on_click="ignore")
                if st.button("Remove", key="remove_" + key):
                    del studio.notes[key]
                    st.rerun()


@st.dialog("Example", width="large")
def _example(mode):
    question, answer = EXAMPLE[mode]
    st.write(question)
    st.markdown(sanitize_mermaid_blocks(answer))
    render_tts_player(answer, "studio_example", studio=True)
    _flashcard(sample_card(mode), prefix="example")


def _flip(key):
    st.session_state[key] = not st.session_state.get(key, False)


def _flashcard(card, prefix="studio"):
    key = f"{prefix}_flipped"
    flipped = st.session_state.get(key, False)
    with st.container(key=f"{prefix}_flash"):
        with st.container(key=f"{prefix}_card_text"):
            show_html("ai_studio/flashcard.html")
            st.markdown(sanitize_mermaid_blocks(card[0]))
            if flipped:
                with st.container(key=f"{prefix}_card_answer"):
                    st.markdown(sanitize_mermaid_blocks(card[1]))
        st.button("Hide answer" if flipped else "Flip to show answer", width="stretch",
                  key=f"{prefix}_flip", on_click=_flip, args=(key,))


def _queue(index):
    st.session_state.studio_pending = index
    st.session_state.studio_flipped = False
    st.rerun()


def _visible_messages(messages):
    """Offer a retry for a previous copy-back without editing the saved conversation."""
    if len(messages) >= 2:
        question, reply = messages[-2:]
        if (question["role"] == "user" and reply["role"] == "assistant"
                and (question.get("mcp") or {}).get("tool") == "notes"
                and not question.get("source")
                and echoes_prompt(question["task"], reply.get("study_result", {}))):
            return [*messages[:-2], dict(question, content=question["task"], needs_tutor=True)]
    return messages


def _question_options(chat, index):
    st.write("For an explanation, ask the online tutor. For local notes, paste a lesson or attach a document.")
    st.caption("Only the question above goes to the tutor when you choose it. "
               "The chat stays online until you select MCP again.")
    with st.container(horizontal=True):
        online = st.button("Ask online tutor", key=f"tutor_{chat.key}_{index}", icon=":material/school:")
        if st.button("Attach a lesson", key=f"attach_lesson_{chat.key}_{index}", icon=":material/attach_file:"):
            st.session_state.studio_dialog = "attach"
            st.rerun()
    if not online:
        return
    question = chat.messages[index]
    # Only replace a previous duplicate when the learner chooses how to proceed.
    if index == len(chat.messages) - 2:
        chat.messages.pop()
    question.pop("needs_tutor", None)
    question["content"] = question["task"]
    _reset_source()
    chat.mcp_tool = ""
    chat.mode = "Understand"
    question.update(mcp=None, mode=chat.mode, tutor_requested=True)
    _queue(index)


def _answer(chat, index, source):
    question = chat.messages[index]
    material = source if question["source"] else None
    if not chat.can_answer(index, material):
        st.session_state.studio_error = "Reattach the original study material to try this question again."
        st.rerun()
    if question.get("mcp") and not question.get("tutor_requested"):
        try:
            result = studio_mcp.generate(
                question["mcp"], question["task"], material, seed=question.get("seed", 0),
            )
            answer, key = studio_mcp.format_result(question["mcp"]["tool"], result)
        except TutorQuestion:
            question["content"] = question["task"]
            question["needs_tutor"] = True
        except ValueError as error:
            st.session_state.studio_error = str(error)
        except Exception as error:
            logger.warning("Studio MCP request failed (%s)", type(error).__name__)
            st.session_state.studio_error = "MCP couldn’t finish. Retry or ask the administrator to check the study tools."
        else:
            if result.get("guide"):
                question["content"] = question["task"]
            question["seed"] = question.get("seed", 0) + 1
            st.session_state.studio_new_reply = chat.answer(
                index, answer, None, answer_key=key, study_result=result,
            )
        st.rerun()
        return
    if question.get("tutor_requested"):
        # Start online with just the approved question, including on retries.
        reply = _request_ai_response(studio_prompt(question["task"], "Understand"), [])
    else:
        reply = _request_ai_response(
            studio_prompt(question["task"], question["mode"], material), chat.ai_history(index),
            image_bytes=(material or {}).get("image"), image_mime_type=(material or {}).get("mime"),
        )
    if reply:
        answer, card = split_reply(reply, question["content"])
        st.session_state.studio_new_reply = chat.answer(index, answer, card)
    elif not st.session_state.get("studio_error"):
        st.session_state.studio_error = "No answer was returned. Please try again."
    st.rerun()


def _message(studio, index, message, fresh):
    if message["role"] == "user":
        with st.container(key=f"studio_ask_{index}"):
            if message.get("source"):
                show_html("ai_studio/reply.html", source=message["source"])
            if message.get("mcp") or message.get("tutor_requested"):
                st.markdown(studio_mcp.plain_text(message["content"]))
            else:
                st.markdown(sanitize_mermaid_blocks(message["content"]))
        return

    key = message["key"]
    with st.container(key="studio_answer_" + key):
        if studio.current.messages[index - 1].get("tutor_requested"):
            st.caption("Nexusclass · Online tutor")
        elif message.get("mcp"):
            if message.get("study_result", {}).get("guide"):
                st.caption("Nexusclass · Offline guide")
            elif message.get("study_result"):
                st.caption("Nexusclass MCP")
            else:
                st.caption("Nexusclass · Online tutor")
        with st.container(key="studio_body_" + key):
            st.markdown(sanitize_mermaid_blocks(message["content"]))
        if message.get("answer_key"):
            with st.expander("Show answer key"):
                st.markdown(message["answer_key"])
        with st.container(key="studio_actions_" + key, horizontal=True, wrap=False, gap=None,
                          vertical_alignment="center"):
            with st.container(width=34):
                render_tts_player(message["content"], "studio_" + key, studio=True)
            action = _controls(
                "actions", "studio_buttons_" + key, text=message["content"],
                rating=message.get("rating"), saved=key in studio.notes,
                fresh=fresh == key, stamp=message["stamp"],
            ).get("type")
        if action == "regenerate":
            _queue(index - 1)
        elif action in ("like", "dislike"):
            message["rating"] = None if message.get("rating") == action else action
            st.rerun()
        elif action == "note":
            studio.toggle_note(message)
            st.rerun()
        if message.get("study_result") and st.button(
            "Download", key="studio_download_" + key, icon=":material/download:", type="tertiary"
        ):
            download_dialog(message)


def _handle_action(event, role, studio, source):
    chat = studio.current
    action = event.get("type")
    if action in ("new", "select"):
        key = event.get("id") if action == "select" else None
        if key == chat.key or (key and key not in studio.chats):
            return
        studio.select(key)
        _reset_source()
        st.rerun()
    elif action == "save" and chat.messages:
        chat.saved = not chat.saved
        st.rerun()
    elif action == "leave":
        _leave()
        st.rerun()
    elif action == "detach":
        _reset_source()
        st.rerun()
    elif action == "mcp_run":
        text = str(event.get("text") or "").strip()
        try:
            options = studio_mcp.settings(event)
            tool = options["tool"]
            material = None if tool == "plan" else source
            studio_mcp.arguments(options, text, material)
        except ValueError as error:
            st.toast(str(error))
            return
        if tool != chat.mcp_tool:
            st.toast("The selected study tool changed. Please check it and try again.")
            return
        title = studio_mcp.TOOLS[tool]
        if tool == "plan":
            unit = "day" if options["days"] == 1 else "days"
            title = f"{title} · {options['days']} {unit} · {options['minutes']} min/day"
        description = title if material else f"{title} · {shorten(text, width=65, placeholder='…')}"
        _queue(chat.question(description, material, task=title if material else text, mcp=options))
    elif action == "send" and not chat.mcp_tool:
        text = str(event.get("text") or "").strip()
        if text and not (source and source.get("error")):
            if event.get("mode") in MODES:
                chat.mode = event["mode"]
            _queue(chat.question(text, source))
    elif action == "mode" and event.get("mode") in MODES:
        if chat.mode != event["mode"]:
            chat.mode = event["mode"]
            st.session_state.studio_flipped = False
            st.rerun()
    elif action == "tools":
        _studio_tools(role, source, studio)
    elif action == "attach":
        _source_panel(role)
    elif action == "notes":
        _notes(studio)
    elif action == "course" and role in ("student", "teacher") and st.session_state.get(f"{role}_data"):
        _choose_note(role)
    elif action == "example":
        _example(chat.mode)
    elif action == "switch":
        _switch_space()
    elif action == "alerts":
        telegram_alerts_dialog()
    elif action == "walk":
        from src.screens.home_screen import _show_home_tutorial
        _show_home_tutorial()


def ai_chat_screen(initial_prompt: str = None, audience: str = None, display_name: str = None):
    state = st.session_state
    role = audience or state.get("login_type") or state.get("user_role")
    profile = state.get(f"{role}_data") or {}
    owner = (role, profile.get(f"{role}_id") or profile.get("id") or display_name)
    if "studio_session" not in state or state.studio_session.owner != owner:
        _reset_source()
        state.studio_session = StudioSession(owner)
        for key in ("studio_pending", "studio_dialog", "studio_new_reply", "studio_error"):
            state.pop(key, None)
    studio = state.studio_session
    chat = studio.current
    if initial_prompt:
        state.pop("smartclass_ai_initial_prompt", None)
        _reset_source()
        chat.mcp_tool = ""
        state.studio_pending = chat.question(initial_prompt)
    source = state.get("studio_upload") or state.get("studio_note")
    pending = state.pop("studio_pending", None)
    fresh = state.pop("studio_new_reply", None)
    busy = pending is not None
    midnight("ai-studio")
    st.html(UI_DIR / "ai_studio/layout.css")
    with st.container(key="studio_page", gap=None):
        nav = _controls(
            "navigation", "studio_nav", current=chat.key, chats=list(studio.recent()),
            name=str(display_name or profile.get("name") or "").strip() or "Guest",
            notes=len(studio.notes), busy=busy,
            destination="Dashboard" if role in ("teacher", "student") else "Home",
        )
        if chat.messages:
            with st.container(key="studio_chat", border=False, height=500, autoscroll=True):
                with st.container(key="studio_thread_" + chat.key):
                    messages = _visible_messages(chat.messages)
                    for index, message in enumerate(messages):
                        _message(studio, index, message, fresh)
                    if busy:
                        st.html(render_html("ai_studio/thinking.html"))
                    error = state.pop("studio_error", None)
                    if error:
                        st.warning(error)
                    if not busy and messages[-1]["role"] == "user":
                        question = messages[-1]
                        if question.get("needs_tutor"):
                            _question_options(chat, len(messages) - 1)
                        elif st.button("Retry question", key="studio_retry"):
                            _queue(len(messages) - 1)
                    last = next((m for m in reversed(messages) if m["role"] == "assistant"), None)
                    if last and last.get("card"):
                        with st.expander("Recall flashcard", icon=":material/style:"):
                            _flashcard(last["card"])
        composer = _controls(
            "composer", "studio_composer_" + chat.key, empty=not chat.messages, mode=chat.mode,
            modes=list(MODES), busy=busy, source=source and source["title"],
            mcpTool=chat.mcp_tool, mcpTools=studio_mcp.TOOLS,
            image=bool(source and source.get("image")),
            error=source and source.get("error"), signedIn=bool(profile),
        )
    if busy:
        _answer(chat, pending, source)
    else:
        dialog = state.pop("studio_dialog", None)
        _handle_action(nav or composer or {"type": dialog}, role, studio, source)
