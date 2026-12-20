import hashlib

import streamlit.components.v1 as components

from src.ui import render_html


MAX_SPEECH_CHUNK_CHARS = 220


def _split_speech_text(text: str) -> list[str]:
    chunks = []
    current = ""

    for token in text.split():
        while len(token) > MAX_SPEECH_CHUNK_CHARS:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(token[:MAX_SPEECH_CHUNK_CHARS])
            token = token[MAX_SPEECH_CHUNK_CHARS:]

        candidate = f"{current} {token}".strip()
        if len(candidate) > MAX_SPEECH_CHUNK_CHARS:
            chunks.append(current)
            current = token
        else:
            current = candidate

    if current:
        chunks.append(current)
    return chunks


def render_tts_player(text: str, key: str) -> None:
    button_id = "speech_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    components.html(
        render_html("shared/tts_player.html", button_id=button_id, chunks=_split_speech_text(text)),
        height=54,
    )
