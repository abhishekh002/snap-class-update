"""Private live-test alerts for teachers and enrolled students."""

from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Lock
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
import streamlit as st


logger = logging.getLogger(__name__)
LINK_DB = Path(__file__).resolve().parents[1] / ".streamlit" / "telegram-links.sqlite3"
LINK_TTL = 300
# Keep existing teacher links intact. Each role has its own account and chat uniqueness.
_LINK_TABLES = {"teacher": "telegram_links", "student": "telegram_student_links"}
_update_lock = Lock()
_deliveries = ThreadPoolExecutor(max_workers=3, thread_name_prefix="telegram-notice")


class LinkError(Exception):
    """A message safe to display without exposing the bot's authenticated URL."""


def bot_token() -> str:
    try:
        return (os.getenv("TELEGRAM_BOT_TOKEN") or st.secrets.get("TELEGRAM_BOT_TOKEN") or "").strip()
    except FileNotFoundError:
        return ""


def manual_chat(teacher_id: str) -> str:
    try:
        chats = st.secrets.get("TELEGRAM_LIVE_TEST_CHATS", {})
    except FileNotFoundError:
        return ""
    return str(chats.get(str(teacher_id), "")).strip()


def _bot_id(token: str) -> str:
    # Never persist the bot credential. Its numeric prefix identifies the bot.
    bot_id, separator, _ = token.partition(":")
    if not separator or not bot_id.isdecimal():
        raise LinkError("Ask your administrator to check the Telegram bot configuration.")
    return bot_id


@contextmanager
def _links(role: str):
    # SQL identifiers come only from the two supported roles.
    table = _LINK_TABLES[role]
    LINK_DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(LINK_DB, timeout=3)) as db, db:
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS {table} (
                bot TEXT NOT NULL, {role} TEXT NOT NULL, chat TEXT NOT NULL,
                PRIMARY KEY (bot, {role}), UNIQUE (bot, chat)
            )
        """)
        yield db, table


def linked_chat(account_id: str, token: str, *, role: str = "teacher") -> str:
    if not LINK_DB.is_file():
        return ""
    with _links(role) as (db, table):
        row = db.execute(f"SELECT chat FROM {table} WHERE bot=? AND {role}=?",
                         (_bot_id(token), account_id)).fetchone()
    return row[0] if row else ""


def disconnect_chat(account_id: str, token: str, *, role: str = "teacher") -> None:
    with _links(role) as (db, table):
        db.execute(f"DELETE FROM {table} WHERE bot=? AND {role}=?", (_bot_id(token), account_id))


def _telegram_read(token: str, method: str):
    try:
        response = requests.get(
            f"https://api.telegram.org/bot{token}/{method}", timeout=4, allow_redirects=False,
        )
        if response.status_code == 409:
            raise LinkError("Another service is receiving this bot’s updates. Ask your administrator for help.")
        if response.status_code == 200:
            payload = response.json()
            if isinstance(payload, dict) and payload.get("ok") is True:
                return payload["result"]
    except (requests.RequestException, ValueError, KeyError):
        pass
    raise LinkError("Telegram could not be reached. Please try again.")


def begin_link(account_id: str, token: str, *, role: str = "teacher") -> dict:
    if role not in _LINK_TABLES or not account_id:
        raise LinkError("Sign in to connect Telegram.")
    bot = _bot_id(token)
    profile = _telegram_read(token, "getMe")
    if not isinstance(profile, dict) or not profile.get("is_bot") or str(profile.get("id")) != bot:
        raise LinkError("Ask your administrator to check the Telegram bot configuration.")
    username = profile.get("username") or ""
    if not re.fullmatch(r"[A-Za-z0-9_]{4,32}", username):
        raise LinkError("This bot has no valid Telegram username.")
    nonce = "nx_" + secrets.token_urlsafe(24)
    return {
        "bot": bot, "role": role, "account": account_id,
        "nonce": nonce, "expires": time.monotonic() + LINK_TTL,
        "url": f"https://t.me/{username}?start={nonce}",
    }


def complete_link(account_id: str, token: str, pending: dict, *, role: str = "teacher") -> bool:
    """Accept only the private Start for this signed-in account, role and bot."""
    bot = _bot_id(token)
    if (role not in _LINK_TABLES or pending.get("role") != role
            or pending.get("account") != account_id or pending.get("bot") != bot
            or time.monotonic() >= pending.get("expires", 0)):
        raise LinkError("This personal link expired. Create a new link to continue.")
    # Serialize simultaneous polls. Leave updates available to other pending links.
    with _update_lock:
        updates = _telegram_read(token, "getUpdates")
    if not isinstance(updates, list):
        raise LinkError("Telegram could not check your connection. Please try again.")
    for update in updates:
        message = update.get("message") or {}
        if message.get("text") != "/start " + pending["nonce"]:
            continue
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        chat_id = chat.get("id")
        if (chat.get("type") != "private" or type(chat_id) is not int or chat_id <= 0
                or sender.get("id") != chat_id or sender.get("is_bot") is not False
                or message.get("forward_origin")):
            continue
        if time.monotonic() >= pending["expires"]:
            raise LinkError("This personal link expired. Create a new link to continue.")
        try:
            with _links(role) as (db, table):
                db.execute(f"INSERT INTO {table} (bot,{role},chat) VALUES (?,?,?)",
                           (bot, account_id, str(chat_id)))
        except sqlite3.IntegrityError:
            raise LinkError(f"This {role} or Telegram account is already connected. Disconnect it first.") from None
        pending.clear()
        return True
    if len(updates) >= 100:
        raise LinkError("The bot’s update queue is full. Ask your administrator to check it.")
    return False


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


def _student_chats(token: str, student_ids: Iterable[str | int]) -> set[str]:
    """Resolve only members of the published subject, without a query per student."""
    if not LINK_DB.is_file():
        return set()
    bot = _bot_id(token)
    with _links("student") as (db, table):
        if not db.execute(f"SELECT 1 FROM {table} WHERE bot=? LIMIT 1", (bot,)).fetchone():
            return set()
        # The enrollment query is lazy, so publication skips it until a student opts in.
        ids = list({str(value) for value in student_ids if value is not None})
        chats = set()
        for offset in range(0, len(ids), 500):
            batch = ids[offset:offset + 500]
            placeholders = ",".join("?" for _ in batch)
            rows = db.execute(
                f"SELECT chat FROM {table} WHERE bot=? AND student IN ({placeholders})",
                (bot, *batch),
            )
            chats.update(row[0] for row in rows)
    return chats


def _deliver(token: str, chat_id: str, text: str) -> None:
    """Isolate failures and keep message contents, credentials and IDs out of logs."""
    if not chat_id.isascii() or not chat_id.isdecimal() or int(chat_id) <= 0:
        logger.warning("Check the Telegram bot and private live-test chat settings.")
        return
    try:
        if send_telegram_message(token, chat_id, text):
            return
    except Exception:
        pass
    logger.warning("Telegram did not confirm the live-test notification.")


def notify_live_test_published(
    *, teacher_id: str, title: str, scheduled_start: datetime,
    duration_minutes: int, topics: list[str], subject_name: str = "",
    student_ids: Iterable[str | int] = (),
) -> None:
    """Send only scheduling details after the database confirms publication."""
    try:
        token = bot_token()
        if not token:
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
            f"New SmartClass live test: {heading}\n"
            f"Starts: {start:%d %b %Y, %I:%M %p} IST (India)\n"
            f"Duration: {duration_minutes} minutes"
        )
        if topic_text:
            text += f"\nTopics: {topic_text}"
    except Exception:
        logger.warning("Could not prepare Telegram live-test alerts.")
        return

    teacher_chat = ""
    try:
        teacher_chat = manual_chat(teacher_id) or linked_chat(str(teacher_id), token)
        if teacher_chat:
            _deliver(token, teacher_chat, text)
    except Exception:
        logger.warning("Could not resolve the teacher's Telegram connection.")

    if not student_ids:
        return
    try:
        chats = _student_chats(token, student_ids)
        # Someone signed in under both roles only needs one copy.
        chats.discard(teacher_chat)
        subject = " ".join(subject_name.split())[:120]
        notice = (f"Course: {subject}\n" if subject else "") + text
        notice += "\nOpen Student Space → Live Tests to view the test."
        # Do not make the teacher wait for every student’s network request.
        for chat in chats:
            _deliveries.submit(_deliver, token, chat, notice)
    except Exception:
        # Notifications must never turn a committed test into a failed publication.
        logger.warning("Could not queue student Telegram live-test alerts.")
