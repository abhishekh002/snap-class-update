import streamlit as st

from src.ui import render_html, show_css, show_html


def style_sunset(view: str):
    """Use a stable view name so widget reruns retain the visitor's scroll position."""
    show_html("sunset.html")
    st.html(render_html("shared/sunset_controller.html", view=view), unsafe_allow_javascript=True)


def style_base_layout():
    show_css("shared/base.css")
