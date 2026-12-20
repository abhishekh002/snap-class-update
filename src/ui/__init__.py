"""Shared templates and assets for the Snap Class interface."""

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
