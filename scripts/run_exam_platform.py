"""Serve the standalone ExamSpace page and inject the public Supabase client config."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
HTML_PATH = ROOT / "exam-platform" / "index.html"
SECRETS_PATH = ROOT / ".streamlit" / "secrets.toml"


def load_config() -> dict[str, str]:
    config = {
        "url": os.environ.get("SUPABASE_URL", "").strip(),
        "anonKey": (os.environ.get("SUPABASE_ANON_KEY") or os.environ.get("SUPABASE_KEY") or "").strip(),
    }
    if SECRETS_PATH.exists():
        with SECRETS_PATH.open("rb") as secrets_file:
            secrets = tomllib.load(secrets_file)
        config["url"] = config["url"] or str(secrets.get("supabase_url", "")).strip()
        config["anonKey"] = config["anonKey"] or str(secrets.get("supabase_key", "")).strip()
    return config


class ExamHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler interface
        if urlsplit(self.path).path in {"/favicon.ico"}:
            self.send_error(404)
            return
        try:
            html = HTML_PATH.read_text(encoding="utf-8")
            config = json.dumps(load_config()).replace("</", "<\\/")
            html = html.replace("<!-- EXAM_CONFIG -->", f"<script>window.EXAM_SUPABASE_CONFIG={config};</script>")
            body = html.encode("utf-8")
        except (OSError, tomllib.TOMLDecodeError) as error:
            self.send_error(500, f"Could not load exam platform configuration: {error}")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # noqa: A002 - interface name
        print(f"[{self.log_date_time_string()}] {format % args}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: localhost only)")
    parser.add_argument("--port", type=int, default=8090, help="HTTP port (default: 8090)")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), ExamHandler)
    print(f"ExamSpace is running at http://{args.host}:{args.port}")
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        print("This is an HTTP development server; use HTTPS for camera/microphone access on non-localhost hosts.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping ExamSpace.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
