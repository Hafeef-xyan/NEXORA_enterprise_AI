"""Request ID and access logging middleware (plain ASGI).

Plain ASGI rather than BaseHTTPMiddleware, so streaming responses
(chat SSE) pass through untouched and the request ID context variable
stays set for the whole request.
"""

import logging
import re
import time
import uuid
from collections.abc import Iterable

from fastapi.responses import JSONResponse
from starlette.routing import compile_path

from app.api.errors import error_body
from app.core.logging import request_id_var
from app.core.metrics import HTTP_DURATION, HTTP_IN_PROGRESS, HTTP_REQUESTS

logger = logging.getLogger("nexora.access")

REQUEST_ID_HEADER = b"x-request-id"
CACHE_CONTROL = b"cache-control"
# A client may send its own ID (to correlate with its logs) if it is
# short and harmless; anything else is replaced.
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
# Prometheus's own scrapes are not traffic.
METRICS_PATH = "/metrics"


RoutePatterns = list[tuple[re.Pattern[str], str]]


def compile_route_templates(templates: Iterable[str]) -> RoutePatterns:
    """Patterns for the app's route templates, in the router's order.

    Stored on app.state by create_app: FastAPI resolves included routers
    on a copy of the request scope, so the middleware matches itself.
    """

    return [(compile_path(template)[0], template) for template in dict.fromkeys(templates)]


def _route_label(scope) -> str:
    """The route's template (/api/v1/conversations/{conversation_id}),
    never the raw path: raw paths carry IDs and would grow without
    bound. Any method matches, so a 405 still gets its route."""

    state = getattr(scope.get("app"), "state", None)
    path = scope.get("path", "")
    for pattern, template in getattr(state, "route_patterns", ()):
        if pattern.match(path):
            return template
    return "unmatched"


class RequestContextMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope.get("headers") or []).get(REQUEST_ID_HEADER, b"").decode("latin-1")
        request_id = incoming if _VALID_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        scope.setdefault("state", {})["request_id"] = request_id

        started = time.perf_counter()
        status_code = 500
        response_started = False
        method = scope.get("method", "")
        measured = scope.get("path") != METRICS_PATH
        if measured:
            HTTP_IN_PROGRESS.labels(method).inc()

        async def send_with_id(message):
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                headers = list(message.get("headers") or [])
                headers.append((REQUEST_ID_HEADER, request_id.encode("latin-1")))
                # API responses carry business and personal data: no
                # browser or proxy may store them, unless a route says
                # otherwise (the answer stream sets its own).
                if not any(name.lower() == CACHE_CONTROL for name, _ in headers):
                    headers.append((CACHE_CONTROL, b"no-store"))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            # Handled here, inside the request context, so the error
            # is logged and answered with this request's ID. (Starlette's
            # own catch-all runs outside the middleware stack.)
            logger.exception("Unhandled error on %s %s", scope.get("method"), scope.get("path"))
            if response_started:
                raise
            response = JSONResponse(
                status_code=500,
                content=error_body(500, "Something went wrong. Please try again."),
            )
            await response(scope, receive, send_with_id)
        finally:
            duration = time.perf_counter() - started
            duration_ms = duration * 1000
            if measured:
                route = _route_label(scope)
                HTTP_IN_PROGRESS.labels(method).dec()
                HTTP_REQUESTS.labels(method, route, str(status_code)).inc()
                HTTP_DURATION.labels(method, route).observe(duration)
            logger.info(
                "%s %s -> %d (%.0f ms)",
                scope.get("method"),
                scope.get("path"),
                status_code,
                duration_ms,
            )
            request_id_var.reset(token)
