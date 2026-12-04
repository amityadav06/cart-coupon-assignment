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
