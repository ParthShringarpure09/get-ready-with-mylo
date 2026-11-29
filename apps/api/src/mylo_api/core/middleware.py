"""HTTP middleware: request ids, access log, last-resort error handler and
security headers. Plain ASGI (no BaseHTTPMiddleware) so streaming responses
and background tasks are unaffected.
"""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from mylo_api.core.logs import request_id_var

log = logging.getLogger("mylo_api.http")

REQUEST_ID_HEADER = "X-Request-ID"
# Accept a caller's id (e.g. from a load balancer) only if it is short and
# plain; otherwise it could be used to inject text into the logs.
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

# Interactive docs load Swagger UI / ReDoc from a CDN, so they get no CSP.
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")
_QUIET_PATHS = {"/health", "/health/ready"}


def _incoming_request_id(scope: Scope) -> str | None:
    for name, value in scope.get("headers", []):
        if name == b"x-request-id":
            candidate = value.decode("latin-1")
            return candidate if _SAFE_ID.match(candidate) else None
    return None


class RequestContextMiddleware:
    """Gives every request an id (echoed as X-Request-ID), writes one access
    log line per request, and turns an unhandled exception into the API's
    error shape instead of a bare 500 page."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _incoming_request_id(scope) or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            log.exception("unhandled error")
            if response_started:
                raise
            response = JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "internal_error",
                        "message": "Something went wrong. Try again.",
                        "request_id": request_id,
                    }
                },
            )
            await response(scope, receive, send_with_id)
        finally:
            # Path only: query strings can carry cursors or search text.
            duration_ms = round((time.perf_counter() - started) * 1000, 1)
            method, path = scope.get("method"), scope.get("path")
            # Health probes run every few seconds; keep them out of INFO logs.
            level = logging.DEBUG if path in _QUIET_PATHS and status < 500 else logging.INFO
            log.log(
                level,
                "%s %s %s %sms",
                method,
                path,
                status,
                duration_ms,
                extra={
                    "method": method,
                    "path": path,
                    "status": status,
                    "duration_ms": duration_ms,
                },
            )
            request_id_var.reset(token)


class SecurityHeadersMiddleware:
    """Defensive headers for a JSON + image API. The API serves no HTML (other
    than the docs, which are off in production), so the CSP denies
    everything."""

    def __init__(self, app: ASGIApp, *, hsts: bool) -> None:
        self.app = app
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_docs = scope.get("path", "").startswith(_DOCS_PATHS)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "no-referrer")
                headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
                headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
                headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
                if not is_docs:
                    headers.setdefault(
                        "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
                    )
                    # Responses are per-user; never let a shared cache keep them.
                    headers.setdefault("Cache-Control", "no-store")
                if self.hsts:
                    headers.setdefault(
                        "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
                    )
            await send(message)

        await self.app(scope, receive, send_with_headers)
