"""Convert every failure into the standard error body (CLAUDE.md section 8).

Clients always get `{"error": {code, message, details, request_id}}`. Stack traces and
SQL never leave the server; they go to the log with the request id instead.
"""

import logging
import sqlite3
from collections.abc import Mapping
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.middleware import REQUEST_ID_HEADER, get_request_id
from app.errors import DomainError, ErrorCode
from app.schemas.errors import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)

RETRY_AFTER_SECONDS = 1
# Messages SQLite uses when the busy timeout expires waiting for the write lock.
_BUSY_MESSAGES = ("database is locked", "database is busy")

_HTTP_STATUS_CODES: dict[int, ErrorCode] = {
    HTTPStatus.NOT_FOUND: ErrorCode.NOT_FOUND,
    HTTPStatus.METHOD_NOT_ALLOWED: ErrorCode.METHOD_NOT_ALLOWED,
}


def error_response(
    request: Request,
    status: int,
    code: ErrorCode,
    message: str,
    details: dict[str, object] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build a JSON error response in the one shape every error uses."""
    request_id = get_request_id(request)
    body = ErrorResponse(
        error=ErrorDetail(code=code, message=message, details=details or {}, request_id=request_id)
    )
    # Set here as well as in the middleware: a 500 bypasses the middleware's response path.
    all_headers = {REQUEST_ID_HEADER: request_id, **(headers or {})}
    return JSONResponse(status_code=status, content=body.model_dump(), headers=all_headers)


def is_busy_error(exc: sqlite3.OperationalError) -> bool:
    """True if SQLite gave up waiting for a lock (retryable), not a real fault."""
    message = str(exc).lower()
    return any(busy in message for busy in _BUSY_MESSAGES)


def install_error_handlers(app: FastAPI) -> None:
    """Register handlers for domain, validation, HTTP, database and unexpected errors."""
    app.add_exception_handler(DomainError, _handle_domain_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _handle_validation_error)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)  # type: ignore[arg-type]
    app.add_exception_handler(sqlite3.OperationalError, _handle_operational_error)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _handle_unexpected_error)
    # The type: ignores above: Starlette types handlers as taking a bare Exception, but
    # it dispatches by the registered class, so the narrower signatures are correct.


def _handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
    logger.info("request_rejected code=%s status=%d", exc.code, exc.status)
    return error_response(request, exc.status, exc.code, exc.message, exc.details)


def _handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Keep only location, message and type: raw pydantic errors can include the input
    # value and exception objects, which may be large, sensitive or not JSON-serialisable.
    errors: list[object] = [
        {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]
    return error_response(
        request,
        HTTPStatus.UNPROCESSABLE_ENTITY,
        ErrorCode.VALIDATION_ERROR,
        "The request is invalid.",
        {"errors": errors},
    )


def _handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = _HTTP_STATUS_CODES.get(exc.status_code, ErrorCode.HTTP_ERROR)
    return error_response(request, exc.status_code, code, str(exc.detail), headers=exc.headers)


def _handle_operational_error(request: Request, exc: sqlite3.OperationalError) -> JSONResponse:
    if is_busy_error(exc):
        logger.warning("database_busy error=%s", exc)
        return error_response(
            request,
            HTTPStatus.SERVICE_UNAVAILABLE,
            ErrorCode.SERVICE_BUSY,
            "The service is busy. Please retry shortly.",
            headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
        )
    return _handle_unexpected_error(request, exc)


def _handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "unhandled_exception request_id=%s type=%s",
        get_request_id(request),
        type(exc).__name__,
        exc_info=exc,
    )
    return error_response(
        request,
        HTTPStatus.INTERNAL_SERVER_ERROR,
        ErrorCode.INTERNAL_ERROR,
        "An unexpected error occurred.",
    )
