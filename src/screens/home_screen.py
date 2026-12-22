import streamlit as st

from src.components.footer import render_footer
from src.components.help_chat import WALKTHROUGH_URL
from src.ui import UI_DIR, midnight, show_html


@st.dialog("Classroom walkthrough", width="large")
def _show_home_tutorial():
    st.video(WALKTHROUGH_URL)


def _open_portal(role, *, exams=False):
    state = st.session_state
    state.login_type = role
    if role == "teacher":
        state.teacher_login_type = "login"
    if exams:
        state.home_exam_role = role


def home_screen():
    st.session_state.pop("home_exam_role", None)
    midnight("home")
    with st.container(key="nx_home"):
        show_html("home/introduction.html")
        with st.container(key="home_top_grid"):
            with st.container(key="home_video"):
                movie = UI_DIR.parent / "assets" / "nexusclass-animated.mp4"
                st.video(str(movie), muted=True, autoplay=True, loop=True,
                         alt="Nexusclass AI classroom introduction")
            with st.container(key="home_overview"):
                show_html("home/portal_heading.html")
                with st.container(key="home_learning_hub"):
                    show_html("home/learning_hub.html")
                    with st.container(key="home_tutorial_action", horizontal=True, gap="small"):
                        if st.button("Open AI Studio", key="home_ai_dashboard_button", type="primary"):
                            from src.components.dialog_ai_chat import open_ai_learning_dialog

                            open_ai_learning_dialog()
                        if st.button("Watch tutorial", key="home_tutorial_button"):
                            _show_home_tutorial()

        with st.container(key="home_portal_grid"):
            for role in ("student", "teacher"):
                with st.container(key=f"home_{role}"):
                    show_html(f"home/{role}_portal.html")
                    st.button(f"Open {role.title()} Space", key=f"home_open_{role}", type="primary",
                              width="stretch", on_click=_open_portal, args=(role,))
            with st.container(key="home_exams"):
                show_html("home/exam_sessions.html")
                with st.container(key="home_exam_actions", horizontal=True, gap="small"):
                    st.button("Take Exam", key="home_take_exam", type="primary", on_click=_open_portal,
                              args=("student",), kwargs={"exams": True})
                    st.button("Manage Exams", key="home_manage_exams", on_click=_open_portal,
                              args=("teacher",), kwargs={"exams": True})
    render_footer()

