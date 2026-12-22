"""Shared server-side Gemini settings and lightweight chat requests."""

import asyncio
import os

import streamlit as st


GEMINI_MODEL = "gemini-flash-lite-latest"
CHAT_TIMEOUT = 12


def get_api_key() -> str:
    try:
        api_key = st.secrets.get("GOOGLE_API_KEY")
    except Exception:
        api_key = None
    api_key = api_key or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("Configure GOOGLE_API_KEY in Streamlit secrets or environment variables.")
    return str(api_key)


async def chat_reply(question: str, history: list[dict], instruction: str) -> str:
    """Send only this conversation to Gemini, without course retrieval or attachments."""
    from google import genai
    from google.genai import types

    contents = []
    for turn in history[-4:]:
        if turn.get("via") in {"online", "gemini"}:
            contents.append(types.UserContent(parts=turn["question"]))
            contents.append(types.ModelContent(parts=turn["answer"]))
    contents.append(types.UserContent(parts=question))
    # Retry a dropped connection or temporary server failure once within the same deadline.
    options = types.HttpOptions(
        timeout=CHAT_TIMEOUT * 1000,
        retry_options=types.HttpRetryOptions(
            attempts=2, initial_delay=0.5, jitter=0.25,
            http_status_codes=[408, 500, 502, 503, 504],
        ),
    )
    async with genai.Client(api_key=get_api_key(), http_options=options).aio as client:
        # Bound the whole request even when DNS returns multiple unreachable addresses.
        response = await asyncio.wait_for(
            client.models.generate_content(
                model=GEMINI_MODEL,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=instruction,
                    temperature=0.3,
                ),
            ),
            timeout=CHAT_TIMEOUT,
        )
    answer = (response.text or "").strip()
    if not answer:
        raise ValueError("Gemini returned an empty answer")
    return answer
