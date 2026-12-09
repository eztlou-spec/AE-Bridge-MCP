"""Optional Streamable HTTP transport with bearer-token authentication.

Default bind is 127.0.0.1. Binding to another interface requires --allow-remote and is
the user's explicit decision (e.g. behind their own HTTPS tunnel for ChatGPT).
"""
from __future__ import annotations

import hmac
import secrets

from ..core import paths
from ..security.token import _restrict


def http_token(rotate: bool = False) -> str:
    f = paths.home() / "http_token"
    if f.exists() and not rotate:
        v = f.read_text(encoding="utf-8").strip()
        if len(v) >= 32:
            return v
    v = secrets.token_urlsafe(32)
    if f.exists():
        f.unlink()
    f.write_text(v, encoding="utf-8")
    _restrict(f)
    return v


class BearerAuth:
    """ASGI middleware: every HTTP request must carry Authorization: Bearer <token>."""

    def __init__(self, app, token: str):
        self.app = app
        self.token = token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope.get("headers") or [])
            auth = headers.get(b"authorization", b"")
            ok = auth.startswith(b"Bearer ") and hmac.compare_digest(auth[7:].strip(), self.token)
            if not ok:
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
                return
        await self.app(scope, receive, send)


def run_http(host: str, port: int, allow_remote: bool) -> None:
    import uvicorn

    from .app import mcp

    if host not in ("127.0.0.1", "localhost", "::1") and not allow_remote:
        raise SystemExit("Refusing to listen on a non-local address without --allow-remote.")
    token = http_token()
    app = mcp.streamable_http_app(host=host)
    print(f"AE Bridge MCP (Streamable HTTP) on http://{host}:{port}/mcp")
    print(f"Header required: Authorization: Bearer <token in {paths.home() / 'http_token'}>")
    uvicorn.run(BearerAuth(app, token), host=host, port=port, log_level="warning")
