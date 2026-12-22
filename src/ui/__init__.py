"""Shared templates and assets for the SmartClass interface."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined


UI_DIR = Path(__file__).resolve().parent
_templates = Environment(
    loader=FileSystemLoader(UI_DIR),
    autoescape=True,
    undefined=StrictUndefined,
)


def render_html(template: str, **values) -> str:
    """Render a project template. Pass user text unescaped to avoid double encoding."""
    return _templates.get_template(template).render(**values)


def read_asset(path: str) -> str:
    """Read an untemplated component script or stylesheet."""
    return (UI_DIR / path).read_text(encoding="utf-8")


def show_html(template: str, **values) -> None:
    import streamlit as st

    st.markdown(render_html(template, **values), unsafe_allow_html=True)


def show_css(stylesheet: str) -> None:
    show_html("shared/stylesheet.html", stylesheet=stylesheet)


def midnight(view: str) -> None:
    """Apply the Nexus UI to portal screens and reuse the scroll-aware sunset controller."""
    import streamlit as st

    # Keep the same CSS mounted while Streamlit replaces the previous screen.
    sheets = (
        "shared/midnight.css", "home/layout.css", "shared/dashboard.css",
        "student/sign_in.css", "student/registration.css", "student/dashboard.css",
        "teacher/auth.css", "teacher/dashboard.css", "teacher/attendance.css",
        "teacher/course_notes.css", "live_test/schedule.css", "live_test/create.css",
    )
    st.html("<style>" + "\n".join(map(read_asset, sheets)) + "</style>")
    st.html(render_html("shared/sunset_controller.html", view=view), unsafe_allow_javascript=True)


def portal_bar(back_key: str, back_action) -> None:
    import streamlit as st

    with st.container(key="nx_bar", horizontal=True, vertical_alignment="center", wrap=False):
        st.markdown(render_html("shared/brand.html"), unsafe_allow_html=True, width="content")
        st.button("Back to Home", key=back_key, icon=":material/chevron_left:", on_click=back_action)
