"""Speech controls shared by AI Studio and the interactive note reader."""

import hashlib
import re
import sys
import textwrap
from html import unescape

import streamlit as st

from src.components import studio_voice
from src.components.speech_audio import SPEECH_COMMAND, requested_clip
from src.ui import read_asset


MAX_SPEECH_CHUNK_CHARS = 220
FIRST_PASSAGE_CHARS = 135
_PLAYER = st.components.v2.component(
    "snapclass_speech",
    html=read_asset("shared/tts_player.html"),
    js=read_asset("shared/tts_player.js"),
)


def _speak_math(match: re.Match) -> str:
    expression = match[0].strip("$")
    expression = re.sub(r"\\(?:left|right)\b|\\[()[\],;!]", " ", expression)
    expression = re.sub(r"\\[dt]?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r" \1 over \2 ", expression)
    expression = re.sub(r"\\sqrt\s*\{([^{}]+)\}", r" square root of \1 ", expression)
    expression = re.sub(r"\\(?:text|mathrm|mathbf|operatorname)\b", "", expression)
    expression = re.sub(r"\\(?:times|cdot)\b|[×*]", " times ", expression)
    expression = re.sub(r"\\div\b|[÷/]", " divided by ", expression)
    expression = re.sub(r"\\geq?\b|>=|≥", " greater than or equal to ", expression)
    expression = re.sub(r"\\leq?\b|<=|≤", " less than or equal to ", expression)
    expression = re.sub(r"\\approx\b|≈", " approximately ", expression)
    expression = re.sub(r"\\([a-zA-Z]+)", r" \1 ", expression)
    expression = re.sub(r"\^(?:\{2\}|2\b)|²", " squared ", expression)
    expression = re.sub(r"\^(?:\{3\}|3\b)|³", " cubed ", expression)
    expression = re.sub(r"(\d)(?=[a-zA-Z](?:\b|_))", r"\1 times ", expression)
    return expression.translate(str.maketrans({
        "^": " to the power of ", "_": " ", "{": " ", "}": " ", "=": " equals ",
        "+": " plus ", "-": " minus ", "<": " less than ", ">": " greater than ",
        "π": " pi ", "√": " square root of ",
    })).strip()


def _speech_text(text: str) -> str:
    """Keep the visual answer intact. Only simplify the spoken copy."""
    text = unescape(text)
    text = re.sub(r"(?ms)^[ \t]*(?:\x60{3}|~~~).*?(?:^[ \t]*(?:\x60{3}|~~~)|\Z)",
                  "See the code block on screen.", text)
    text = re.sub(r"!?\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"(?m)^[ \t]*(?:#{1,6}|[-+*>])\s+", "", text)
    text = re.sub(r"(?m)^(?=[ \t|:=-]*---)[ \t|:=-]+$", "", text)
    text = re.sub(r"\$\$[\s\S]+?\$\$|\$[^\n$]+\$|\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\]",
                  _speak_math, text)
    text = re.sub(r"[*\x60]|__|~~", "", text)
    text = re.sub(r"(?<![a-zA-Z])Hz\b", " hertz", text)
    text = re.sub(r"\bmin\b(?=\s*—)", "minutes", text)
    text = text.replace(" — ", ". ").replace("\u2003", ". ")
    text = text.replace("·", ", ").replace("|", ", ").replace("×", " times ")
    text = re.sub(r"[ \t]+([,.?!:;])", r"\1", text)
    text = re.sub(r"(?<=[\w)])\s*\n+", ". ", text)
    return " ".join(text.split()).strip(" ,")


def _split_speech_text(text: str, *, conversational: bool = False) -> list[str]:
    chunks = []
    for sentence in re.split(r"(?<=[.!?])\s+", _speech_text(text)):
        width = FIRST_PASSAGE_CHARS if conversational and not chunks else MAX_SPEECH_CHUNK_CHARS
        for part in textwrap.wrap(sentence, width, break_on_hyphens=False):
            # Start with a short passage and let the player queue the rest.
            limit = FIRST_PASSAGE_CHARS if conversational and len(chunks) == 1 else MAX_SPEECH_CHUNK_CHARS
            if chunks and len(chunks[-1]) + 1 + len(part) <= limit:
                chunks[-1] += " " + part
            else:
                chunks.append(part)
    return chunks


@st.fragment
def render_tts_player(text: str, key: str, *, studio: bool = False) -> None:
    neural = studio and studio_voice.available()
    if neural:
        studio_voice.warm_up()
    chunks = _split_speech_text(text, conversational=neural)
    # Remount if the answer or installed voice changes, discarding queued passages.
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    voice = "piper" if neural else "system"
    player_key = f"speech_{key}_{voice}_{digest}"
    request = st.session_state.get(player_key, {}).get("request")
    _PLAYER(
        key=player_key, height="content" if studio else 54,
        data={
            "chunks": chunks, "studio": studio, "offline": neural or bool(SPEECH_COMMAND),
            "preferClip": neural or (studio and sys.platform == "win32"),
            "clip": requested_clip(chunks, request, studio=studio),
        },
        on_request_change=lambda: None,
    )
