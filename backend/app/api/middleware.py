"""Request ID and access logging middleware (plain ASGI).

Plain ASGI rather than BaseHTTPMiddleware, so streaming responses
(chat SSE) pass through untouched and the request ID context variable
stays set for the whole request.
"""

import logging
import re
import time
import uuid

from fastapi.responses import JSONResponse

from app.api.errors import error_body
from app.core.logging import request_id_var

logger = logging.getLogger("nexora.access")

REQUEST_ID_HEADER = b"x-request-id"
CACHE_CONTROL = b"cache-control"
# A client may send its own ID (to correlate with its logs) if it is
# short and harmless; anything else is replaced.
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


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
            duration_ms = (time.perf_counter() - started) * 1000
            logger.info(
                "%s %s -> %d (%.0f ms)",
                scope.get("method"),
                scope.get("path"),
                status_code,
                duration_ms,
            )
            request_id_var.reset(token)
