"""Local English narration for AI Studio. Keep the model in memory, never the answers."""

from functools import lru_cache
from importlib.util import find_spec
from io import BytesIO
import logging
from pathlib import Path
import re
from threading import Lock, Thread
import wave

import numpy as np


logger = logging.getLogger(__name__)
VOICE_DIR = Path(__file__).resolve().parents[2] / "tmp" / "studio_voice" / "vits-piper-en_US-lessac-medium"
MODEL = VOICE_DIR / "en_US-lessac-medium.onnx"
_lock = Lock()


def available() -> bool:
    return (
        MODEL.is_file()
        and (VOICE_DIR / "tokens.txt").is_file()
        and (VOICE_DIR / "espeak-ng-data" / "phondata").is_file()
        and find_spec("sherpa_onnx") is not None
    )


@lru_cache(maxsize=1)
def _engine():
    import sherpa_onnx as sherpa

    voice = sherpa.OfflineTtsVitsModelConfig(
        model=str(MODEL), tokens=str(VOICE_DIR / "tokens.txt"),
        data_dir=str(VOICE_DIR / "espeak-ng-data"),
    )
    config = sherpa.OfflineTtsConfig(
        model=sherpa.OfflineTtsModelConfig(vits=voice, num_threads=4),
        silence_scale=0.9,
    )
    if not config.validate():
        raise ValueError("Invalid local voice configuration")
    return sherpa.OfflineTts(config)


@lru_cache(maxsize=1)
def warm_up() -> None:
    """Load the model once in the background. Only Listen generates speech."""
    def load():
        try:
            with _lock:
                _engine()
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            logger.warning("Studio voice preload failed (%s)", type(error).__name__)

    Thread(target=load, name="studio-voice-loader", daemon=True).start()


def narrate(text: str) -> bytes | None:
    """Read a short passage with a breath between sentences and a slightly slower pace for math."""
    try:
        with _lock:
            engine = _engine()
            parts = []
            for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
                if not any(c.isalnum() for c in sentence):
                    continue
                math = re.search(r"\d|\b(?:equals|squared|divided by)\b", sentence)
                result = engine.generate(sentence, sid=0, speed=0.92 if math else 0.96)
                rate = result.sample_rate
                samples = np.asarray(result.samples, dtype=np.float32)
                if not samples.size or not np.isfinite(samples).all() or not np.any(samples):
                    return None
                parts.append(samples)
                pause = 0.26 if sentence.endswith("?") else 0.16
                parts.append(np.zeros(round(rate * pause), dtype=np.float32))
        if not parts:
            return None
        audio = np.concatenate(parts)
        data = BytesIO()
        with wave.open(data, "wb") as output:
            output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            output.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        return data.getvalue()
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        logger.warning("Studio voice unavailable (%s). Using the system voice.", type(error).__name__)
        return None
