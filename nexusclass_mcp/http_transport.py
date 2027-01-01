"""Optional private HTTP transport for trusted, non-browser MCP clients."""

import asyncio
import os
import re
from secrets import compare_digest

from starlette.responses import Response

from nexusclass_mcp.limits import RequestWindow

REQUEST_TIMEOUT_SECONDS = 15


class PrivateMCP:
    def __init__(self, app):
        token = os.environ.get("NEXUSCLASS_MCP_TOKEN", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", token):
            raise SystemExit("Set NEXUSCLASS_MCP_TOKEN to a random 32–256 character URL-safe token.")
        self._authorization = b"Bearer " + token.encode("ascii")
        self.app = app
        self.requests = RequestWindow(60)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":  # Forward the SDK lifespan.
            return await self.app(scope, receive, send)

        async def reject(status, **headers):
            await Response(status_code=status, headers=headers)(scope, receive, send)

        wait = self.requests.retry_after()
        if wait:
            return await reject(429, **{"Retry-After": str(wait)})
        values = [v for k, v in scope["headers"] if k == b"authorization"]
        if len(values) != 1 or not compare_digest(values[0], self._authorization):
            return await reject(401, **{"WWW-Authenticate": "Bearer"})
        if any(k == b"origin" for k, _ in scope["headers"]):
            return await reject(403)
        if scope["path"] != "/mcp" or scope["query_string"]:
            return await reject(404)
        if scope["method"] != "POST":
            return await reject(405, Allow="POST")

        started = False

        async def forward(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await asyncio.wait_for(self.app(scope, receive, forward), timeout=REQUEST_TIMEOUT_SECONDS)
        except TimeoutError:
            if not started:
                return await reject(504)
            raise  # Close a partial response without sending a second status.


def serve(server):
    import uvicorn

    app = PrivateMCP(server.streamable_http_app())
    uvicorn.run(
        app, host="127.0.0.1", port=8000, proxy_headers=False, ws="none",
        access_log=False, log_config=None, limit_concurrency=16, timeout_keep_alive=5,
    )
