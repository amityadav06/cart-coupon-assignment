"""Request-id middleware: every request gets an id for logs and error bodies."""

import re
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.observability import request_id_var

REQUEST_ID_HEADER = "X-Request-ID"
# Accept a caller-supplied id only if it is short and plain, so it cannot inject
# fake key=value pairs or newlines into our logs.
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def resolve_request_id(header_value: str | None) -> str:
    """Use the caller's X-Request-ID if it is safe, else generate a new one."""
    if header_value and _SAFE_REQUEST_ID.fullmatch(header_value):
        return header_value
    return str(uuid.uuid4())


def get_request_id(request: Request) -> str:
    """The id assigned to this request (falls back to a fresh one if unset)."""
    request_id = getattr(request.state, "request_id", None)
    if isinstance(request_id, str):
        return request_id
    return resolve_request_id(request.headers.get(REQUEST_ID_HEADER))


def install_request_id_middleware(app: FastAPI) -> None:
    """Assign the id, expose it to logging, and echo it in the response header."""

    async def assign_request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    app.add_middleware(BaseHTTPMiddleware, dispatch=assign_request_id)
