"""Exercise the private HTTP transport in memory, with ephemeral test credentials."""

import asyncio
import secrets
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp.server.fastmcp.server import Settings
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nexusclass_mcp import http_transport
from nexusclass_mcp.limits import RequestWindow


class PrivateTransportTests(unittest.TestCase):
    def setUp(self):
        self.token = secrets.token_urlsafe(32)
        self.headers = {
            "Authorization": "Bearer " + self.token,
            "Accept": "application/json, text/event-stream",
        }

    def protect(self, app):
        with patch.object(http_transport, "os") as env:
            env.environ = {"NEXUSCLASS_MCP_TOKEN": self.token}
            return http_transport.PrivateMCP(app)

    def test_fails_closed_without_valid_configuration(self):
        for self.token in ("", secrets.token_urlsafe(6), " " * 40):
            with self.assertRaises(SystemExit):
                self.protect(None)

    def test_only_authenticated_posts_and_rate_is_bounded(self):
        app = self.protect(None)
        app.requests = RequestWindow(6)
        client = TestClient(app)
        self.assertEqual(client.post("/mcp").status_code, 401)
        wrong = {"Authorization": "Bearer " + secrets.token_urlsafe(32)}
        self.assertEqual(client.post("/mcp", headers=wrong).status_code, 401)
        self.assertEqual(client.post("/mcp", headers=list(self.headers.items()) * 2).status_code, 401)
        self.assertEqual(client.get("/mcp", headers=self.headers).status_code, 405)
        self.assertEqual(client.post("/mcp?x=1", headers=self.headers).status_code, 404)
        browser = {**self.headers, "Origin": "https://example.invalid"}
        self.assertEqual(client.post("/mcp", headers=browser).status_code, 403)
        limited = client.post("/mcp", headers=self.headers)
        self.assertEqual(limited.status_code, 429)
        self.assertGreater(int(limited.headers["Retry-After"]), 0)

    def test_slow_request_is_cancelled(self):
        cancelled = []

        async def slow(scope, receive, send):
            try:
                await asyncio.sleep(5)
            finally:
                cancelled.append(True)

        with patch.object(http_transport, "REQUEST_TIMEOUT_SECONDS", 0.05):
            response = TestClient(self.protect(slow)).post("/mcp", headers=self.headers)
        self.assertEqual(response.status_code, 504)
        self.assertTrue(cancelled)

    def test_real_handshake_tools_prompt_and_size_limits(self):
        with patch.dict(Settings.model_config, env_file=None):
            from nexusclass_mcp.server import server

        app = self.protect(server.streamable_http_app())
        with TestClient(app, base_url="http://127.0.0.1:8000", headers=self.headers) as client:
            def rpc(method, **params):
                message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
                response = client.post("/mcp", json=message)
                self.assertEqual(response.status_code, 200)
                return response.json()["result"]

            hello = rpc("initialize", protocolVersion="2025-06-18", capabilities={},
                        clientInfo={"name": "study-test", "version": "1"})
            self.assertEqual(hello["serverInfo"]["name"], "Nexusclass")
            self.assertEqual(len(rpc("tools/list")["tools"]), 3)
            self.assertEqual(rpc("prompts/list")["prompts"][0]["name"], "studio_lesson")
            lesson = "Waves transfer energy. Gravity is a force."
            for name, args in [("make_study_notes", {"text": lesson}), ("create_quiz", {"text": lesson}),
                               ("create_study_plan", {"topics": ["Waves"]})]:
                result = rpc("tools/call", name=name, arguments=args)
                self.assertFalse(result["isError"])
                self.assertTrue(result["structuredContent"])
            bad = rpc("tools/call", name="make_study_notes", arguments={"text": "A" * 30001})
            self.assertTrue(bad["isError"])
            oversized = b"x" * (256 * 1024 + 1)
            self.assertEqual(client.post("/mcp", content=oversized).status_code, 413)
            self.assertEqual(client.post("/mcp", content=iter([oversized])).status_code, 413)
