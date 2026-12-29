"""Request IDs, access logs, metrics, security headers and the last-resort error handler.

This is plain ASGI middleware: it adds no task per request and does not buffer streamed responses,
which the Phase 7 answer stream needs.
"""

import re
import time
import uuid

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from novasearch.api.errors import problem
from novasearch.metrics import HTTP_DURATION, HTTP_REQUESTS

log = structlog.get_logger(__name__)

# Accept only plain IDs from callers, so that nobody can inject text into the logs.
_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")
_KNOWN_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
_QUIET_ROUTES = frozenset({"/health/live", "/health/ready"})


class RequestMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        supplied = Headers(scope=scope).get("x-request-id", "")
        request_id = supplied if _REQUEST_ID.fullmatch(supplied) else uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        status = 500
        started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Frame-Options"] = "DENY"
            await send(message)

        start = time.perf_counter()
        try:
            await self.app(scope, receive, send_with_headers)
        except Exception:
            log.exception("unhandled_error")
            if started:
                raise  # too late for an error body: let the server drop the connection
            await problem(500, request_id=request_id)(scope, receive, send_with_headers)
        finally:
            elapsed = time.perf_counter() - start
            # The template ("/x/{id}"), never the raw path, keeps metric labels bounded.
            route = getattr(scope.get("route"), "path", "unmatched")
            method = scope["method"] if scope["method"] in _KNOWN_METHODS else "OTHER"
            HTTP_REQUESTS.labels(method, route, status).inc()
            HTTP_DURATION.labels(method, route).observe(elapsed)
            if route not in _QUIET_ROUTES or status >= 500:
                # The query string is left out on purpose: it will hold what people search for.
                log.info(
                    "request",
                    method=method,
                    route=route,
                    status=status,
                    duration_ms=round(elapsed * 1000, 2),
                )
