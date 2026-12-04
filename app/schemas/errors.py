"""The one error body every failing response uses."""

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Error payload. Clients branch on `code`, never on `message`."""

    code: str
    message: str
    details: dict[str, object] = Field(default_factory=dict)
    request_id: str


class ErrorResponse(BaseModel):
    """Top-level error envelope: `{"error": {...}}`."""

    error: ErrorDetail


def error_responses(*statuses: int) -> dict[int | str, dict[str, object]]:
    """OpenAPI `responses=` entries documenting that these statuses use ErrorResponse."""
    return {status: {"model": ErrorResponse} for status in statuses}
