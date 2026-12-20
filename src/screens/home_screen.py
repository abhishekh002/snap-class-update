import streamlit as st
import streamlit.components.v1 as components

from src.components.header import LOGO_DATA_URI
from src.components.footer import render_footer
from src.components.dialog_ai_chat import open_ai_learning_dialog
from src.ui import render_html, show_css, show_html
from src.ui.base_layout import style_base_layout, style_sunset


@st.dialog("Classroom walkthrough", width="large")
def _show_home_tutorial():
    components.html(
        render_html("home_tutorial.html"),
        height=590,
    )


def home_screen():
    # Returning home cancels a pending exam sign-in.
    st.session_state.pop("home_exam_role", None)
    style_sunset("home")
    style_base_layout()

    show_html("home/introduction.html", logo_url=LOGO_DATA_URI)

    show_html("home/portal_heading.html")

    with st.container(key="home_portal_grid"):
        col1, col2, exams = st.columns(3, gap="medium")

        with col1:
            show_html("home/student_portal.html")
            if st.button('Student Portal', type='primary', icon=':material/arrow_outward:', icon_position='right', width='stretch'):
                st.session_state['login_type']='student'
                st.rerun()

        with col2:
            show_html("home/teacher_portal.html")
            if st.button('Teacher Portal', type='primary', icon=':material/arrow_outward:', icon_position='right', width='stretch'):
                st.session_state['login_type']='teacher'
                st.rerun()

        with exams:
            show_html("home/exam_sessions.html")
            with st.container(key="home_exam_actions", horizontal=True, gap="small"):
                if st.button("Take exam", key="home_take_exam", type="primary", width="stretch"):
                    st.session_state["home_exam_role"] = "student"
                    st.session_state["login_type"] = "student"
                    st.rerun()
                if st.button("Manage exams", key="home_manage_exams", width="stretch"):
                    st.session_state["home_exam_role"] = "teacher"
                    st.session_state["teacher_login_type"] = "login"
                    st.session_state["login_type"] = "teacher"
                    st.rerun()

    with st.container(key="home_learning_hub"):
        copy_column, open_column, tutorial_column = st.columns(
            [6.8, 1.6, 1.6], vertical_alignment="center", gap="large"
        )
        with copy_column:
            show_html("home/learning_hub.html")
        with open_column:
            if st.button(
                "Open AI Studio",
                key="home_ai_dashboard_button",
                icon=":material/arrow_forward:",
                icon_position="right",
                type="primary",
                width="stretch",
            ):
                open_ai_learning_dialog()
        with tutorial_column:
            with st.container(key="home_tutorial_action"):
                if st.button(
                    "Watch tutorial",
                    key="home_tutorial_button",
                    icon=":material/play_circle:",
                    type="secondary",
                    width="stretch",
                ):
                    _show_home_tutorial()

    show_css("home/layout.css")
    render_footer()

