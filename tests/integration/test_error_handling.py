"""Every failure uses the standard error body, and nothing internal leaks to clients."""

import sqlite3
from collections.abc import Iterator

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.config import Settings
from app.errors import InsufficientStock, StockShortage
from app.main import create_app


class QuantityBody(BaseModel):
    quantity: int = Field(gt=0)


def _probe_router() -> APIRouter:
    """Test-only routes that fail in each way the handlers must cover."""
    router = APIRouter(prefix="/_probe")

    @router.get("/domain")
    def domain_error() -> None:
        raise InsufficientStock([StockShortage(product_id="p-3", requested=5, available=3)])

    @router.post("/validate")
    def validate(body: QuantityBody) -> QuantityBody:
        return body

    @router.get("/locked")
    def locked() -> None:
        raise sqlite3.OperationalError("database is locked")

    @router.get("/crash")
    def crash() -> None:
        raise RuntimeError("SELECT secret FROM internals")

    return router


@pytest.fixture
def probe_client(settings: Settings) -> Iterator[TestClient]:
    app: FastAPI = create_app(settings)
    app.include_router(_probe_router())
    # raise_server_exceptions=False: inspect the 500 response the client would really get.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_domain_error_shape(probe_client: TestClient) -> None:
    response = probe_client.get("/_probe/domain", headers={"X-Request-ID": "req-123"})

    assert response.status_code == 409
    assert response.headers["X-Request-ID"] == "req-123"
    assert response.json() == {
        "error": {
            "code": "INSUFFICIENT_STOCK",
            "message": "Not enough stock for one or more products.",
            "details": {"items": [{"product_id": "p-3", "requested": 5, "available": 3}]},
            "request_id": "req-123",
        }
    }


@pytest.mark.parametrize(
    "payload",
    [{"quantity": 0}, {"quantity": -1}, {"quantity": "abc"}, {"quantity": None}, {}],
)
def test_validation_errors_use_standard_shape(
    probe_client: TestClient, payload: dict[str, object]
) -> None:
    response = probe_client.post("/_probe/validate", json=payload)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"]["errors"][0]["loc"][0] == "body"


def test_malformed_json_is_a_validation_error(probe_client: TestClient) -> None:
    response = probe_client.post(
        "/_probe/validate", content=b"{not json", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_unknown_route_uses_standard_shape(probe_client: TestClient) -> None:
    response = probe_client.get("/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_locked_database_returns_503_with_retry_after(probe_client: TestClient) -> None:
    response = probe_client.get("/_probe/locked")

    assert response.status_code == 503
    assert response.headers["Retry-After"] == "1"
    assert response.json()["error"]["code"] == "SERVICE_BUSY"


def test_unexpected_error_is_generic_500_without_leaking(
    probe_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    response = probe_client.get("/_probe/crash", headers={"X-Request-ID": "req-crash"})

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "INTERNAL_ERROR"
    assert error["request_id"] == "req-crash"
    assert "SELECT" not in response.text
    assert "Traceback" not in response.text
    # Full detail goes to the server log, tied to the request id.
    assert any("req-crash" in record.getMessage() for record in caplog.records)


def test_request_id_generated_when_missing_or_unsafe(probe_client: TestClient) -> None:
    generated = probe_client.get("/health").headers["X-Request-ID"]
    unsafe = probe_client.get("/health", headers={"X-Request-ID": "bad id level=ERROR"})

    assert len(generated) == 36  # uuid4
    assert unsafe.headers["X-Request-ID"] != "bad id level=ERROR"
