"""I3: a retried checkout returns the same order with no second charge or decrement."""

import sqlite3

from fastapi.testclient import TestClient

from tests.fakes import RecordingPaymentGateway
from tests.integration.helpers import (
    cart_status,
    cart_with,
    checkout,
    count_rows,
    error_code,
    run_concurrently,
    set_stock,
    stock,
)


def test_checkout_retry_idempotent_sequential(
    client: TestClient, conn: sqlite3.Connection, payment_gateway: RecordingPaymentGateway
) -> None:
    cart_id = cart_with(client, {"p-4": 2})

    first = checkout(client, cart_id, "retry-key")
    second = checkout(client, cart_id, "retry-key")

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.headers["Idempotent-Replayed"] == "true"
    assert second.json() == first.json()
    assert stock(conn, "p-4") == 198
    assert count_rows(conn, "orders") == 1
    assert payment_gateway.charges == [1998]


def test_checkout_retry_idempotent_concurrent(
    client: TestClient, conn: sqlite3.Connection, payment_gateway: RecordingPaymentGateway
) -> None:
    """Eight copies of one request arrive at once (e.g. a client retrying on timeout)."""
    cart_id = cart_with(client, {"p-4": 2})

    responses = run_concurrently(8, lambda _: checkout(client, cart_id, "same-key"))

    statuses = sorted(r.status_code for r in responses)
    assert statuses == [200] * 7 + [201]
    assert len({r.text for r in responses}) == 1  # every body identical
    assert stock(conn, "p-4") == 198
    assert count_rows(conn, "orders") == 1
    assert payment_gateway.charges == [1998]


def test_idempotency_key_reuse_with_different_payload_is_422(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    cart_id = cart_with(client, {"p-4": 2})
    assert checkout(client, cart_id, "key-1").status_code == 201

    different_body = checkout(client, cart_id, "key-1", {"expected_total_cents": 1998})

    assert different_body.status_code == 422
    assert error_code(different_body) == "IDEMPOTENCY_KEY_REUSED"


def test_idempotency_key_reuse_for_another_cart_is_422(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    first_cart = cart_with(client, {"p-4": 1})
    other_cart = cart_with(client, {"p-1": 1})
    assert checkout(client, first_cart, "key-1").status_code == 201

    response = checkout(client, other_cart, "key-1")

    assert response.status_code == 422
    assert error_code(response) == "IDEMPOTENCY_KEY_REUSED"
    assert cart_status(conn, other_cart) == "OPEN"
    assert stock(conn, "p-1") == 50


def test_failed_attempt_is_not_stored_so_same_key_can_retry_after_fix(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    cart_id = cart_with(client, {"p-3": 2})
    set_stock(conn, "p-3", 1)

    failed = checkout(client, cart_id, "key-1")
    assert failed.status_code == 409
    assert count_rows(conn, "idempotency_keys") == 0

    set_stock(conn, "p-3", 5)  # restocked
    retried = checkout(client, cart_id, "key-1")

    assert retried.status_code == 201
    assert stock(conn, "p-3") == 3
