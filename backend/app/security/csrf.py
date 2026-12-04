"""CSRF protection: double-submit cookie plus an Origin check.

Auth cookies are SameSite=Lax, which already stops most cross-site POSTs. On top of that,
every state-changing `/api/` request must echo the readable `clintra_csrf` cookie in an
`X-CSRF-Token` header. A cross-site page can neither read the cookie nor set the header.
"""

import hmac
import json
import secrets
from http.cookies import SimpleCookie
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..config import Settings
from ..log import request_id_var
from .tokens import CSRF_COOKIE

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def _cookie(headers: Headers, name: str) -> str | None:
    raw = headers.get("cookie")
    if not raw:
        return None
    jar = SimpleCookie()
    try:
        jar.load(raw)
    except Exception:
        return None
    morsel = jar.get(name)
    return morsel.value if morsel else None


class CSRFMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings):
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        cookie_token = _cookie(headers, CSRF_COOKIE)
        path: str = scope["path"]

        if scope["method"] in UNSAFE and path.startswith("/api/"):
            header_token = headers.get("x-csrf-token", "")
            origin = headers.get("origin")
            ok = bool(cookie_token) and hmac.compare_digest(cookie_token, header_token)
            if origin is not None and not self._origin_allowed(origin, headers.get("host")):
                ok = False
            if not ok:
                await self._reject(send)
                return

        new_token = None if cookie_token else secrets.token_urlsafe(32)

        async def send_with_cookie(message: Message) -> None:
            if new_token and message["type"] == "http.response.start":
                secure = "; Secure" if self.settings.cookie_secure else ""
                cookie = f"{CSRF_COOKIE}={new_token}; Path=/; SameSite=Lax{secure}"
                message.setdefault("headers", [])
                message["headers"].append((b"set-cookie", cookie.encode()))
            await send(message)

        scope.setdefault("state", {})["csrf_token"] = cookie_token or new_token
        await self.app(scope, receive, send_with_cookie)

    def _origin_allowed(self, origin: str, host: str | None) -> bool:
        """The configured origin, or the request's own origin (same-origin deployments can
        be reached on several hostnames, e.g. Cloud Run's two service URLs)."""
        if origin == self.settings.app_origin:
            return True
        return bool(host) and urlsplit(origin).netloc == host

    async def _reject(self, send: Send) -> None:
        body = json.dumps(
            {
                "error": {
                    "code": "csrf_failed",
                    "message": "Security check failed. Refresh the page and try again.",
                    "request_id": request_id_var.get(),
                }
            }
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
