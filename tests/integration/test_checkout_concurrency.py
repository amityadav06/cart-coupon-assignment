"""Races: many buyers for the last unit (I1), many checkouts of one cart (I2).

Requests are released together by a barrier and each one opens its own database
connection, so they genuinely compete for SQLite's write lock.
"""

import sqlite3

from fastapi.testclient import TestClient

from tests.fakes import RecordingPaymentGateway
from tests.integration.helpers import (
    cart_with,
    checkout,
    count_rows,
    error_code,
    run_concurrently,
    set_stock,
    stock,
)


def test_oversell_concurrent(
    client: TestClient, conn: sqlite3.Connection, payment_gateway: RecordingPaymentGateway
) -> None:
    """10 carts each hold 1 unit of a product with 1 left: exactly one wins."""
    carts = [cart_with(client, {"p-3": 1}) for _ in range(10)]
    set_stock(conn, "p-3", 1)

    responses = run_concurrently(10, lambda i: checkout(client, carts[i], f"key-{i}"))

    winners = [r for r in responses if r.status_code == 201]
    losers = [r for r in responses if r.status_code != 201]
    assert len(winners) == 1
    assert {(r.status_code, error_code(r)) for r in losers} == {(409, "INSUFFICIENT_STOCK")}
    assert stock(conn, "p-3") == 0
    assert count_rows(conn, "orders") == 1
    assert len(payment_gateway.charges) == 1


def test_cart_checked_out_once(
    client: TestClient, conn: sqlite3.Connection, payment_gateway: RecordingPaymentGateway
) -> None:
    """Five different keys for the same cart at once (e.g. a double-clicked button
    on two devices): exactly one order, the rest 409."""
    cart_id = cart_with(client, {"p-4": 1})

    responses = run_concurrently(5, lambda i: checkout(client, cart_id, f"key-{i}"))

    assert sorted(r.status_code for r in responses) == [201, 409, 409, 409, 409]
    assert {error_code(r) for r in responses if r.status_code == 409} == {
        "CART_ALREADY_CHECKED_OUT"
    }
    assert count_rows(conn, "orders") == 1
    assert stock(conn, "p-4") == 199
    assert len(payment_gateway.charges) == 1
