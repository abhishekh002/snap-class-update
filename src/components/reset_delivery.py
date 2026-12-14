"""Server-side email delivery and optional Telegram alerts for teacher resets."""

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

import requests
import streamlit as st

from src.components.resend_email import send_password_reset_email

logger = logging.getLogger(__name__)


def _setting(name):
    value = os.environ.get(name)
    if not value:
        try:
            value = st.secrets.get(name) or st.secrets.get(name.lower())
        except FileNotFoundError:
            return ""
    return str(value or "").strip()


def send_reset_code(recipient, code):
    sender = _setting("GMAIL_SMTP_EMAIL")
    password = "".join(_setting("GMAIL_APP_PASSWORD").split())
    if not (sender and password):
        api_key = _setting("RESEND_API_KEY")
        from_email = _setting("RESEND_FROM_EMAIL")
        if api_key and from_email:
            return send_password_reset_email(api_key, from_email, recipient, code)
        raise RuntimeError("Password reset email is unavailable.")

    message = EmailMessage()
    message["From"] = formataddr(("Nexusclass AI", sender))
    message["To"] = recipient
    message["Subject"] = "Your Nexusclass AI password reset code"
    message.set_content(
        f"Your teacher password reset code is {code}.\n\n"
        "It expires in 10 minutes. Keep this code private. "
        "If you did not request a reset, you can ignore this email."
    )
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as client:
        client.starttls(context=ssl.create_default_context())
        client.login(sender, password)
        client.send_message(message, from_addr=sender, to_addrs=[recipient])


def notify_reset_event(teacher_id, *, completed=False):
    """Only the account identifier and event go to the configured admin chat."""
    token = _setting("TELEGRAM_BOT_TOKEN")
    chat_id = _setting("TELEGRAM_BOT_CHAT_ID")
    if not token or not chat_id:
        return

    event = "Password changed" if completed else "Password reset code emailed"
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": f"Nexusclass AI • Teacher {teacher_id}\n{event}."},
            timeout=3,
            allow_redirects=False,
        )
        result = response.json() if response.status_code == 200 else None
        if isinstance(result, dict) and result.get("ok") is True:
            return
    except (requests.RequestException, ValueError):
        # Telegram exceptions can contain the bot token in the request URL.
        pass
    logger.warning("Telegram did not confirm the teacher password reset alert.")
