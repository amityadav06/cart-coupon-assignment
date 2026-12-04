"""Logging setup and request-id propagation into every log line."""

import logging
from contextvars import ContextVar

NO_REQUEST_ID = "-"

# Set per request by the request-id middleware. Starlette copies the context into the
# worker thread that runs a sync endpoint, so service-layer logs see the same value.
request_id_var: ContextVar[str] = ContextVar("request_id", default=NO_REQUEST_ID)


class RequestIdLogFilter(logging.Filter):
    """Attach the current request id to every log record as `request_id`."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


def configure_logging(level: str) -> None:
    """Configure key=value logging on the root logger, tagged with the request id."""
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s level=%(levelname)s request_id=%(request_id)s "
        "logger=%(name)s %(message)s",
    )
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, RequestIdLogFilter) for f in handler.filters):
            handler.addFilter(RequestIdLogFilter())
