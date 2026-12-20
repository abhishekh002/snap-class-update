import streamlit as st

from src.ui import show_html


def render_footer():
    st.divider()
    show_html("shared/footer.html")
