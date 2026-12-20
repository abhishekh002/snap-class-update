import io
import os
from urllib.parse import urlencode, urlsplit, urlunsplit

import segno
import streamlit as st

from src.ui import show_html


def _get_app_base_url():
    configured_url = (
        os.environ.get("AI_ATTENDANCE_PUBLIC_URL")
        or st.secrets.get("public_app_url")
        or os.environ.get("SNAPCLASS_PUBLIC_URL")
    )
    app_url = configured_url or st.context.url
    if not app_url:
        return None

    parsed_url = urlsplit(app_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        return None

    base_path = parsed_url.path.rstrip("/")
    return urlunsplit((parsed_url.scheme, parsed_url.netloc, base_path, "", ""))


@st.dialog("Share Class Link", width="large")
def share_subject_dialog(subject_name, subject_code):
    app_base_url = _get_app_base_url()
    if app_base_url is None:
        st.error(
            "Could not determine the app URL. Set AI_ATTENDANCE_PUBLIC_URL or "
            "public_app_url, or open the app through its public URL."
        )
        return

    join_url = f"{app_base_url}/?{urlencode({'join-code': subject_code})}"
    show_html("dialogs/share_subject.html", subject_name=subject_name)

    qr = segno.make(join_url)
    out = io.BytesIO()
    qr.save(out, kind='png', scale=10, border=1)

    col1, col2 = st.columns([1.15, 0.85], gap="large", vertical_alignment="center")

    with col1:
        with st.container(border=True):
            show_html("dialogs/share_heading.html", kind="link", label="Copy link")
            st.caption("Students can open this link to join the class.")
            st.code(join_url, language="text")
            show_html("dialogs/share_heading.html", kind="link", label="Class join code")
            st.code(str(subject_code), language="text")
            st.caption("Use the copy button on either code block to share it by message or email.")

    with col2:
        with st.container(border=True):
            show_html("dialogs/share_heading.html", kind="qr", label="Scan to join")
            st.image(out.getvalue(), width=220)
            st.caption("Open your phone camera and point it at this code.")
