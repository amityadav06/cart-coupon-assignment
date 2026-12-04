import logging
import sqlite3
from collections.abc import Mapping
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.errors import DomainError, ErrorCode
from app.core.log import REQUEST_ID_HEADER, get_request_id
from app.schemas.error import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)


def error_response(
    request: Request,
    status: int,
    code: ErrorCode,
    message: str,
    details: dict[str, object] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    request_id = get_request_id(request)
    body = ErrorResponse(
        error=ErrorDetail(code=code, message=message, details=details or {}, request_id=request_id)
    )
    # Set here too: a 500 skips the middleware that normally adds it.
    all_headers = {REQUEST_ID_HEADER: request_id, **(headers or {})}
    return JSONResponse(body.model_dump(), status_code=status, headers=all_headers)


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    def domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return error_response(request, exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Raw pydantic errors can echo input and hold non-JSON objects; keep the basics.
        errors: list[object] = [
            {"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()
        ]
        return error_response(
            request, 422, ErrorCode.VALIDATION_ERROR, "Invalid request.", {"errors": errors}
        )

    @app.exception_handler(HTTPException)
    def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.HTTP_ERROR
        return error_response(request, exc.status_code, code, str(exc.detail), headers=exc.headers)

    @app.exception_handler(sqlite3.OperationalError)
    def database_error(request: Request, exc: sqlite3.OperationalError) -> JSONResponse:
        # Busy timeout expired waiting for the write lock: retryable, not a server fault.
        if "locked" in str(exc) or "busy" in str(exc):
            logger.warning("database_busy")
            return error_response(
                request,
                HTTPStatus.SERVICE_UNAVAILABLE,
                ErrorCode.SERVICE_BUSY,
                "Service busy, please retry.",
                headers={"Retry-After": "1"},
            )
        return unexpected_error(request, exc)

    @app.exception_handler(Exception)
    def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Full detail goes to the log only; never leak stack traces or SQL to clients.
        logger.error("unhandled_exception request_id=%s", get_request_id(request), exc_info=exc)
        return error_response(request, 500, ErrorCode.INTERNAL_ERROR, "Unexpected error.")
