"""Install AI Studio's local English voice. Run with .venv/Scripts/python scripts/setup_studio_voice.py."""

import hashlib
from pathlib import Path
import tarfile
import tempfile

import requests


MODEL = "vits-piper-en_US-lessac-medium"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{MODEL}.tar.bz2"
SHA256 = "9e3febfacf0abf4270172d2958bcec246032b7e88efc2720840cc80c93de334e"
DEST = Path(__file__).resolve().parents[1] / "tmp" / "studio_voice"


def main():
    DEST.mkdir(exist_ok=True, parents=True)
    digest = hashlib.sha256()
    print("Downloading Piper Lessac for local playback...", flush=True)
    with tempfile.TemporaryFile(dir=DEST) as download:
        with requests.get(URL, stream=True, timeout=(15, 90)) as response:
            response.raise_for_status()
            for chunk in response.iter_content(512 * 1024):
                digest.update(chunk)
                download.write(chunk)
        if digest.hexdigest() != SHA256:
            raise ValueError("Voice download failed verification. Run setup again.")
        download.seek(0)
        print("Verified download. Installing...", flush=True)
        with tarfile.open(fileobj=download, mode="r:bz2") as archive:
            for item in archive:
                if item.isfile() and item.name.startswith(MODEL + "/"):
                    archive.extract(item, DEST, filter="data")
    print("Installed voice in", DEST / MODEL)


if __name__ == "__main__":
    main()
