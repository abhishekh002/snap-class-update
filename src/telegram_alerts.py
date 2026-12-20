"""Optional direct Telegram alerts for live tests and password resets.

Set TELEGRAM_BOT_TOKEN and a teacher ID to private chat ID mapping at the top
level of Streamlit secrets, e.g. TELEGRAM_LIVE_TEST_CHATS = { "42" = "123456789" }.
The password-reset admin chat is deliberately separate.
"""

import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
import streamlit as st


logger = logging.getLogger(__name__)


def send_telegram_message(token: str, chat_id: str, text: str) -> bool:
    """Send once to the caller's chosen chat without exposing credentials on failure."""
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "link_preview_options": {"is_disabled": True}},
            timeout=3,
            allow_redirects=False,
        )
        result = response.json() if response.status_code == 200 else None
        return isinstance(result, dict) and result.get("ok") is True
    except (requests.RequestException, ValueError):
        # Request exceptions may include the bot token in the URL.
        return False


def notify_live_test_published(
    *, teacher_id: str, title: str, scheduled_start: datetime,
    duration_minutes: int, topics: list[str],
) -> None:
    """Only send the scheduling fields, once, after the database confirms publication."""
    try:
        chats = st.secrets.get("TELEGRAM_LIVE_TEST_CHATS", {})
        chat_id = str(chats.get(str(teacher_id), "")).strip()
        if not chat_id:
            return
        token = (os.getenv("TELEGRAM_BOT_TOKEN") or st.secrets.get("TELEGRAM_BOT_TOKEN") or "").strip()
        if not token or not chat_id.isascii() or not chat_id.isdecimal() or int(chat_id) <= 0:
            logger.warning("Check the Telegram bot and private live-test chat settings.")
            return

        start = scheduled_start.astimezone(ZoneInfo("Asia/Kolkata"))
        # Bound the two free-text fields so a long topic list cannot hide the schedule.
        heading = " ".join(title.split())
        topic_text = ", ".join(" ".join(topic.split()) for topic in topics if topic.strip())
        if len(heading) > 500:
            heading = heading[:499] + "…"
        if len(topic_text) > 3300:
            topic_text = topic_text[:3299] + "…"
        text = (
            f"New Snap-Class live test: {heading}\n"
            f"Starts: {start:%d %b %Y, %I:%M %p} IST (India)\n"
            f"Duration: {duration_minutes} minutes"
        )
        if topic_text:
            text += f"\nTopics: {topic_text}"

        if send_telegram_message(token, chat_id, text):
            return
    except FileNotFoundError:
        # Streamlit has no secrets file. Notifications are optional.
        return
    except Exception:
        # A failed notification must never turn a committed test into a failed publish.
        pass
    logger.warning("Telegram did not confirm the live-test notification.")
