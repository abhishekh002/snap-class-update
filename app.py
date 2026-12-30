
from pathlib import Path
import sys

from dotenv import load_dotenv
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
project_root_text = str(PROJECT_ROOT)
if project_root_text in sys.path:
    sys.path.remove(project_root_text)
sys.path.insert(0, project_root_text)

from src.screens.home_screen import home_screen
from src.components.help_chat import render_help_chat

PAGE_ICON_PATH = PROJECT_ROOT / "src" / "assets" / "page-icon.png"
load_dotenv(PROJECT_ROOT / ".env")


def main():
    st.set_page_config(
        page_title='Nexusclass AI - Classroom Learning',
        page_icon=str(PAGE_ICON_PATH),
        layout="wide",
    )
    for key, default in {
        "login_type": None,
        "teacher_data": None,
        "student_data": None,
        "is_logged_in": False,
        "user_role": None,
    }.items():
        if key not in st.session_state:
            st.session_state[key] = default

    if st.query_params.get("reset_token"):
        st.session_state["login_type"] = "teacher"
        st.session_state["teacher_login_type"] = "login"
        st.session_state["teacher_data"] = None

    attendance = st.session_state.get("attendance_session")
    if attendance is not None and not attendance.belongs_to_login(st.session_state):
        st.session_state.pop("attendance_session", None)

    # Keep the entry screen independent of the AI, database and recognition clients.
    if st.session_state.get("smartclass_page") == "ai":
        from src.components.dialog_ai_chat import ai_chat_screen

        ai_chat_screen(
            initial_prompt=st.session_state.get("smartclass_ai_initial_prompt"),
            audience=st.session_state.get("smartclass_ai_audience"),
            display_name=st.session_state.get("smartclass_ai_name"),
        )
    else:
        match st.session_state['login_type']:
            case 'teacher':
                from src.screens.teacher_screen import teacher_screen

                teacher_screen()

            case 'student':
                from src.screens.student_screen import student_screen

                student_screen()

            case None:
                home_screen()

    if not st.session_state.get("examspace_entry"):
        render_help_chat()

    join_code = st.query_params.get("join-code")
    if join_code:
        if st.session_state.get("login_type") != "student":
            st.session_state["login_type"] = "student"
            st.rerun()
        student_data = st.session_state.get("student_data")
        if isinstance(student_data, dict) and student_data.get("student_id") is not None:
            from src.components.dialog_auto_enroll import auto_enroll_dialog

            auto_enroll_dialog(join_code)


main()
