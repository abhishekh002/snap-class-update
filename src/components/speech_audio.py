"""AI Studio narration and offline fallback voices for the shared reader."""

import base64
import logging
import os
import shutil
import subprocess
import sys
import wave
from io import BytesIO
from pathlib import Path

import numpy as np

from src.components import studio_voice

logger = logging.getLogger(__name__)

# Never interpolate answer text into commands. WinRT returns a PCM WAV in memory.
_WINDOWS_SPEECH = r"""
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType=WindowsRuntime]
$synth = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::new()
try {
    if ($preferFemale) {
        $voices = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices |
            Where-Object { $_.Gender -eq "Female" -and $_.Language -like "en-*" }
        $voice = $voices | Where-Object { $_.DisplayName -eq "Microsoft Zira" } | Select-Object -First 1
        if (-not $voice) { $voice = $voices | Select-Object -First 1 }
        if ($voice) { $synth.Voice = $voice }
    }
    $synth.Options.AudioVolume = 1.0
    $synth.Options.SpeakingRate = 0.94
    $reader = [IO.StreamReader]::new([Console]::OpenStandardInput(), [Text.Encoding]::UTF8)
    $operation = $synth.SynthesizeTextToStreamAsync($reader.ReadToEnd())
    $asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq "AsTask" -and $_.IsGenericMethod -and $_.GetParameters().Length -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -like "IAsyncOperation?1"
    } | Select-Object -First 1
    $task = $asTask.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
    $stream = $task.Invoke($null, @($operation)).GetAwaiter().GetResult()
    [IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream).CopyTo([Console]::OpenStandardOutput())
} finally {
    $synth.Dispose()
}
"""


def _speech_command(*, studio=False):
    if sys.platform == "win32":
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        if shell.is_file():
            preference = "$preferFemale = $true\n" if studio else "$preferFemale = $false\n"
            return [str(shell), "-NoProfile", "-NonInteractive", "-Command", preference + _WINDOWS_SPEECH]
    engine = shutil.which("espeak-ng")
    if engine:
        voice = ["-v", "en-us+f3"] if studio else []
        return [engine, "--stdout", "--stdin", "-s", "155", *voice]
    return None


SPEECH_COMMAND = _speech_command()
STUDIO_SPEECH_COMMAND = _speech_command(studio=True)
# Bound memory per clip even when an entire document is open in the reader.
CHUNKS_PER_CLIP = 6


def _level_speech(wav: bytes) -> bytes:
    """Lift quiet speech toward -16 dBFS RMS and gently limit the loudest peaks."""
    with wave.open(BytesIO(wav)) as source:
        if source.getsampwidth() != 2:
            return wav
        params = source.getparams()
        samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
    if not samples.size:
        return wav
    signal = samples.astype(np.float32) / 32768
    rms = float(np.sqrt(np.mean(signal * signal)))
    signal *= min(3.0, max(1.0, 0.158 / max(rms, 0.001)))
    peaks = np.abs(signal) > 0.70
    excess = (np.abs(signal[peaks]) - 0.70) / 0.27
    signal[peaks] = np.sign(signal[peaks]) * (0.70 + 0.27 * np.tanh(excess))
    buffer = BytesIO()
    with wave.open(buffer, "wb") as target:
        target.setparams(params)
        target.writeframes((signal * 32768).astype("<i2").tobytes())
    return buffer.getvalue()


def requested_clip(chunks: list[str], request, *, studio=False) -> dict | None:
    """Only read valid offsets into the server's current answer, never client text."""
    command = STUDIO_SPEECH_COMMAND if studio else SPEECH_COMMAND
    if not isinstance(request, dict):
        return None
    start, token = request.get("start"), request.get("token")
    if type(start) is not int or not 0 <= start < len(chunks) or type(token) is not int:
        return None
    if studio and studio_voice.available():
        wav = studio_voice.narrate(chunks[start])
        if wav:
            return {"token": token, "end": start + 1,
                    "wav": base64.b64encode(_level_speech(wav)).decode("ascii")}
    if not command:
        return {"token": token, "end": start, "wav": None}
    end = min(start + CHUNKS_PER_CLIP, len(chunks))
    response = {"token": token, "end": end, "wav": None}
    try:
        wav = subprocess.run(
            command,
            input=" ".join(chunks[start:end]).encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
            timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        if len(wav) > 44 and wav[:4] == b"RIFF" and wav[8:12] == b"WAVE":
            response["wav"] = base64.b64encode(_level_speech(wav)).decode("ascii")
    except (OSError, subprocess.SubprocessError, wave.Error, EOFError) as error:
        logger.warning("Local speech failed (%s)", type(error).__name__)
    return response
