"""I5: a checkout that fails after taking stock leaves no trace.

Payment is charged after stock is decremented, so a declined (or crashing) payment
is the hardest case: the rollback must restore stock, keep the cart OPEN, and leave
no order and no idempotency row behind.
"""

import sqlite3
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.fakes import RecordingPaymentGateway
from tests.integration.helpers import (
    cart_status,
    cart_with,
    checkout,
    count_rows,
    error_code,
    stock,
)


def _assert_untouched(conn: sqlite3.Connection, cart_id: str) -> None:
    assert (stock(conn, "p-1"), stock(conn, "p-3")) == (50, 3)
    assert cart_status(conn, cart_id) == "OPEN"
    assert count_rows(conn, "orders") == 0
    assert count_rows(conn, "order_items") == 0
    assert count_rows(conn, "idempotency_keys") == 0


def test_payment_failure_rolls_back_then_retry_succeeds(
    client: TestClient, conn: sqlite3.Connection, payment_gateway: RecordingPaymentGateway
) -> None:
    cart_id = cart_with(client, {"p-1": 1, "p-3": 2})
    payment_gateway.decline = True

    response = checkout(client, cart_id, "key-1")

    assert response.status_code == 402
    assert error_code(response) == "PAYMENT_FAILED"
    assert response.json()["error"]["details"] == {"reason": "card_declined"}
    _assert_untouched(conn, cart_id)

    payment_gateway.decline = False
    retried = checkout(client, cart_id, "key-1")

    assert retried.status_code == 201
    assert (stock(conn, "p-1"), stock(conn, "p-3")) == (49, 1)
    assert payment_gateway.charges == [7999 + 2 * 3499] * 2


@pytest.fixture
def crash_client(
    settings: Settings, payment_gateway: RecordingPaymentGateway
) -> Iterator[TestClient]:
    """A client that returns 500 responses instead of re-raising server errors."""
    app = create_app(settings, payment_gateway)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_unexpected_error_mid_checkout_rolls_back(
    crash_client: TestClient, conn: sqlite3.Connection, payment_gateway: RecordingPaymentGateway
) -> None:
    """A bug (here, the gateway raising) is not a domain error, but must still undo
    everything: write_transaction rolls back on any exception."""
    cart_id = cart_with(crash_client, {"p-1": 1, "p-3": 2})
    payment_gateway.crash = True

    response = checkout(crash_client, cart_id, "key-1")

    assert response.status_code == 500
    assert error_code(response) == "INTERNAL_ERROR"
    _assert_untouched(conn, cart_id)
