import base64
from pathlib import Path


LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "smartclass-ai-logo-animated.svg"
LOGO_DATA_URI = f"data:image/svg+xml;base64,{base64.b64encode(LOGO_PATH.read_bytes()).decode('ascii')}"
