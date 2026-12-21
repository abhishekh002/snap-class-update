import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st
from google.genai.errors import APIError

from src.ai.agent import ask_snapclass_ai
from src.components.markdown_utils import sanitize_mermaid_blocks
from src.components.tts_player import render_tts_player
from src.ai.studio import (
    EXAMPLE, FILE_TYPES, MAX_UPLOAD_MB, MODES, sample_card, source_from_file,
    split_reply, studio_prompt,
)
from src.database.notes_db import get_note_download, get_notes_for_student, get_notes_for_teacher
from src.ui import UI_DIR, midnight, render_html, show_html

logger = logging.getLogger(__name__)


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
    except RuntimeError as error:
        st.error(str(error))
        return None
    except APIError as error:
        status_code = getattr(error, "code", None)
        logger.warning("Gemini tutor request failed with HTTP status %s", status_code)
        if status_code == 429:
            st.warning("Gemini reached a request or usage limit. Please wait and try again later.")
            return None
        if status_code in {500, 502, 503, 504}:
            st.warning("Gemini is temporarily busy across its available models. Your question is still here; please try again shortly.")
            return None
        st.warning(f"Gemini could not answer this request (HTTP {status_code}). Check the API key and model access.")
        return None
    except Exception as error:
        logger.warning("Unexpected tutor failure (%s)", type(error).__name__)
        st.warning("I could not get a response from Gemini just now. Please try again.")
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


def _clear():
    st.session_state.update(snapclass_ai_messages=[], studio_example=False, studio_flipped=False)
    st.session_state.pop("studio_retry_prompt", None)
    st.session_state.pop("studio_suggestion", None)
    st.session_state.pop("smartclass_ai_initial_prompt", None)


def _reset_source():
    st.session_state.pop("studio_note", None)
    st.session_state.pop("studio_upload", None)
    st.session_state.studio_flipped = False
    st.session_state["studio_file_version"] = st.session_state.get("studio_file_version", 0) + 1


def _suggest(mode, prompt):
    st.session_state.update(studio_mode=mode, studio_suggestion=prompt)


@st.dialog("Telegram Alerts")
def _alerts():
    st.write("Teachers can receive a private Telegram alert when they publish a live test.")
    st.write("The alert includes the title, start time, duration and topics. Your administrator can connect your teacher account to a private Telegram chat.")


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


def _studio_tools(role, source):
    with st.popover("Studio tools"):
        with st.container(key="studio_menu", gap="xsmall"):
            st.button("Clear chat", key="smartclass_ai_clear", icon=":material/delete_sweep:",
                      width="stretch", on_click=_clear)
            st.caption("Suggested actions")
            if source:
                actions = [("Understand", "Explain the key ideas"), ("Notes", "Make concise study notes"),
                           ("Practice", "Generate 5 practice MCQs")]
            else:
                topic = "this topic" if st.session_state.snapclass_ai_messages else "gradient descent"
                actions = [("Understand", f"Explain {topic} intuitively"), ("Plan", "Build a 3-day revision plan"),
                           ("Practice", "Generate 5 practice MCQs")]
            for mode, prompt in actions:
                st.button(prompt, key=f"studio_suggest_{mode}", width="stretch", on_click=_suggest,
                          args=(mode, prompt), disabled=bool(source and source.get("error")))
            st.caption("Navigation")
            for target, label in (("student", "Student Space"), ("teacher", "Teacher Space"), ("exam", "ExamSpace")):
                if st.button(label, key=f"studio_to_{target}", type="tertiary", width="stretch"):
                    if role and target not in (role, "exam") and st.session_state.get(f"{role}_data"):
                        _switch_space()
                    else:
                        _leave(target)
                        st.rerun()
            if st.button("Telegram Alerts", key="studio_alerts", type="tertiary", width="stretch"):
                _alerts()
            if st.button("Walkthrough", icon=":material/play_circle:", key="studio_walk", width="stretch"):
                from src.screens.home_screen import _show_home_tutorial
                _show_home_tutorial()


def _navigation(role, source, last):
    with st.container(key="studio_heading", horizontal=True, vertical_alignment="center"):
        show_html("ai_studio/workspace.html")
        with st.container(key="studio_toolbar", horizontal=True, vertical_alignment="center", width="content"):
            destination = "Dashboard" if role in ("teacher", "student") else "Home"
            st.button(destination, key="smartclass_ai_back", icon=":material/arrow_back:", on_click=_leave)
            if last:
                with st.container(key="studio_listen", width=90):
                    render_tts_player(last["content"], "studio_latest", studio=True)
            _studio_tools(role, source)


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


def _source_panel(role):
    state = st.session_state
    signed_in = bool(role and state.get(f"{role}_data"))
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
        if signed_in and st.button("Choose a course note", key="studio_pick", icon=":material/menu_book:", width="stretch"):
            _choose_note(role)
    return source


def _message(message, index):
    user = message["role"] == "user"
    with st.container(key=f"studio_{'ask' if user else 'answer'}_{index}"):
        show_html("ai_studio/reply.html", user=user, source=message.get("source"), stamp=message.get("stamp"))
        st.markdown(sanitize_mermaid_blocks(message["content"]))


def _flip():
    st.session_state.studio_flipped = not st.session_state.get("studio_flipped", False)


def _flashcard(card):
    flipped = st.session_state.get("studio_flipped", False)
    with st.container(key="studio_flash"):
        st.html("<h3>Recall Flashcard</h3>")
        with st.container(key="studio_card_text"):
            show_html("ai_studio/flashcard.html")
            st.markdown(sanitize_mermaid_blocks(card[0]))
            if flipped:
                with st.container(key="studio_card_answer"):
                    st.markdown(sanitize_mermaid_blocks(card[1]))
        st.button("Hide answer" if flipped else "Flip to show answer", width="stretch",
                  key="studio_flip", on_click=_flip)


def _select_mode(mode):
    st.session_state.update(studio_mode=mode, studio_flipped=False)


def ai_chat_screen(initial_prompt: str = None, audience: str = None, display_name: str = None):
    state = st.session_state
    role = audience or state.get("login_type") or state.get("user_role")
    profile = state.get(f"{role}_data") or {}
    owner = (role, profile.get(f"{role}_id") or profile.get("id") or display_name)
    if state.get("studio_owner") != owner:
        _reset_source()
        state.update(studio_owner=owner, snapclass_ai_messages=[], studio_flipped=False,
                     studio_example=True, studio_mode="Understand")
        state.pop("studio_suggestion", None)
        state.pop("studio_retry_prompt", None)
    history = state.snapclass_ai_messages
    if initial_prompt:
        state.pop("smartclass_ai_initial_prompt", None)
        _reset_source()
    midnight("ai-studio")
    st.html(UI_DIR / "ai_studio/layout.css")
    with st.container(key="studio_page"):
        header = st.container()
        with st.container(key="studio_modes"):
            for option, (icon, _) in MODES.items():
                st.button(option, key=f"studio_mode_{option}", icon=f":material/{icon}:", width="stretch",
                          type="primary" if state.studio_mode == option else "secondary",
                          on_click=_select_mode, args=(option,))

        # Reserve the left column first so keyboard and phone reading order match the layout.
        with st.container(key="studio_grid"):
            chat = st.container(key="studio_main")
            side = st.container(key="studio_side")
        with side:
            source = _source_panel(role)
        invalid = bool(source and "error" in source)
        mode = state.studio_mode
        with chat:
            stream = st.container(key="studio_chat", border=False, autoscroll=bool(history),
                                  height=410 if history else "content")
            with st.container(key="studio_composer"):
                question = st.chat_input("Ask anything about your topic or uploaded file...",
                                         key="smartclass_ai_input", disabled=invalid)

        suggestion = state.pop("studio_suggestion", None)
        retry = state.pop("studio_retry_prompt", None)
        request = initial_prompt or suggestion or retry or question
        example = not history and state.studio_example and not source and not request
        last = next((m for m in reversed(history) if m["role"] == "assistant"), None)
        if example:
            example_question, example_answer = EXAMPLE[mode]
            last = {"role": "assistant", "mode": mode, "content": example_answer, "card": sample_card(mode)}
        with header:
            _navigation(role, source, last)
        if last and last.get("card"):
            with side:
                _flashcard(last["card"])
        with stream:
            if example:
                st.html('<span class="nx-example-badge">Example</span>')
                _message({"role": "user", "content": example_question}, 0)
                _message(last, 1)
            elif not history and not request:
                name = (display_name or profile.get("name") or "").strip()
                title = "What would you like to study" + (f", {name}" if name else "") + "?"
                st.subheader(title)
                st.caption("Choose a mode and type a question, or find suggestions in Studio tools.")
            for index, msg in enumerate(history):
                _message(msg, index)
            if request and not invalid:
                state.studio_example = False
                state.studio_flipped = False
                material = source or {}
                user = {"role": "user", "content": request, "source": material.get("title")}
                history.append(user)
                _message(user, len(history)-1)
                task = request
                if suggestion and len(history) == 1 and not source:
                    task += " The example topic is gradient descent."
                with st.spinner("Working on your answer…"):
                    reply = _request_ai_response(
                        studio_prompt(task, mode, source), history[:-1],
                        image_bytes=material.get("image"), image_mime_type=material.get("mime"),
                    )
                if reply:
                    answer, card = split_reply(reply, request)
                    history.append({
                        "role": "assistant", "mode": mode, "content": answer, "card": card,
                        "source": material.get("title"),
                        "stamp": datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%I:%M %p"),
                    })
                    st.rerun()
            if history and history[-1]["role"] == "user":
                st.button("Retry question", key="studio_retry", on_click=_retry)


def _retry():
    question = st.session_state.snapclass_ai_messages.pop()
    st.session_state.studio_retry_prompt = question["content"]
