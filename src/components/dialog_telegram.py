"""Connect a signed-in student's or teacher's private Telegram chat."""

import sqlite3

import streamlit as st

from src import telegram_alerts as alerts


def _account() -> tuple[str, str]:
    role = st.session_state.get("login_type")
    if role not in ("teacher", "student"):
        return "", ""
    profile = st.session_state.get(f"{role}_data") or {}
    account_id = profile.get(f"{role}_id")
    if account_id is None and role == "teacher":
        account_id = profile.get("id")
    return role, str(account_id) if account_id is not None else ""


def clear_telegram_link():
    st.session_state.pop("telegram_pending", None)


def dashboard_telegram_button():
    """Keep alert settings available above the section menu on both dashboards."""
    if st.button("Telegram Alerts", key="nx_telegram_alerts", icon=":material/send:", width="stretch"):
        telegram_alerts_dialog()


def _pending_for(role, account):
    pending = st.session_state.get("telegram_pending") or {}
    if not account or pending.get("role") != role or pending.get("account") != account:
        clear_telegram_link()
        return None
    return pending


@st.fragment(run_every=4)
def _wait_for_start():
    role, account = _account()
    pending = _pending_for(role, account)
    if not pending:
        return

    if "error" not in pending and not pending.get("connected"):
        try:
            if alerts.complete_link(account, alerts.bot_token(), pending, role=role):
                pending.update(role=role, account=account, connected=True)
        except alerts.LinkError as error:
            pending["error"] = str(error)
        except (OSError, sqlite3.Error):
            pending["error"] = "The app could not save your Telegram connection."

    if "error" in pending:
        st.warning(pending["error"])
        st.caption("Close and reopen Telegram Alerts to try again.")
    elif pending.get("connected"):
        st.success("Telegram connected. You can close this window.")
    else:
        st.write("Open your personal link, tap **Start** in Telegram, then return here.")
        st.link_button("Open Telegram", pending["url"], type="primary", width="stretch")
        st.caption("Waiting for Start. Keep this window open. Your link expires in five minutes. "
                   "Keep it private.")


@st.dialog("Telegram Alerts", on_dismiss=clear_telegram_link)
def telegram_alerts_dialog():
    role, account = _account()
    pending = _pending_for(role, account)
    if not account:
        st.info("Sign in to Student Space or Teacher Space to get live-test alerts. "
                "Then open Telegram Alerts here or on your dashboard and select Connect Telegram.")
        return

    if role == "student":
        st.write("Get a private Telegram message when a teacher publishes a live test "
                 "in one of your enrolled subjects. It includes the course, test title, "
                 "start time, duration and topics.")
    else:
        st.write("Get a private message with the title, start time, duration and topics "
                 "whenever you publish a live test.")
    try:
        token = alerts.bot_token()
        if not token:
            st.info("Ask your administrator to configure the Telegram bot.")
            return
        if role == "teacher" and alerts.manual_chat(account):
            clear_telegram_link()
            st.info("Your administrator manages this Telegram connection.")
            return
        if alerts.linked_chat(account, token, role=role):
            clear_telegram_link()
            status = st.empty()
            if status.button("Disconnect Telegram", width="stretch"):
                alerts.disconnect_chat(account, token, role=role)
                status.info("Telegram disconnected. You will no longer receive live-test alerts.")
            else:
                st.success("Telegram connected.")
            return

        if not pending:
            connect = st.empty()
            if not connect.button("Connect Telegram", type="primary", width="stretch"):
                return
            st.session_state.telegram_pending = alerts.begin_link(account, token, role=role)
            connect.empty()
        _wait_for_start()
    except alerts.LinkError as error:
        st.warning(str(error))
    except (OSError, sqlite3.Error):
        st.error("The app could not access your Telegram connection. Try again later.")
