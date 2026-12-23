"""One error response shape for the whole API.

    {"error": {"code": "not_found", "message": "...", "request_id": "...",
               "details": [...]}}

- code: stable, machine-readable (the frontend switches on it);
- message: safe to show to the user;
- request_id: matches the X-Request-ID header and the server logs;
- details: only for validation errors (which field, what is wrong).

Unexpected exceptions are logged with their traceback and answered
with a generic 500: internal messages never reach the client.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import current_request_id

logger = logging.getLogger(__name__)

ERROR_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    410: "gone",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    502: "bad_gateway",
    503: "service_unavailable",
    504: "timeout",
}


def error_body(
    status_code: int, message: str, details: list | None = None, code: str | None = None
) -> dict:
    error: dict[str, Any] = {
        "code": code or ERROR_CODES.get(status_code, f"http_{status_code}"),
        "message": message,
        "request_id": current_request_id(),
    }
    if details:
        error["details"] = details
    return {"error": error}


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return JSONResponse(
        status_code=exc.status_code,
        # An exception may name a more specific code, such as "busy".
        content=error_body(exc.status_code, message, code=getattr(exc, "code", None)),
        headers=getattr(exc, "headers", None),
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    details = [
        {
            # ("body", "message") -> "body.message"
            "field": ".".join(str(part) for part in error.get("loc", ())),
            "message": error.get("msg", "Invalid value"),
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=error_body(422, "The request is invalid.", details),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content=error_body(500, "Something went wrong. Please try again."),
    )


def register_error_handlers(app: FastAPI) -> None:
    # Starlette types handlers as taking any Exception; each of these is
    # registered for, and only called with, its own exception type.
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_exception_handler)
