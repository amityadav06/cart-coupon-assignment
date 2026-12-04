# Checkout behaviour, idempotency (I3) and rollback on failure (I5).
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.utils import (
    RecordingPaymentGateway,
    cart_status,
    cart_with,
    checkout,
    count_rows,
    error_code,
    set_stock,
    stock,
)


def _assert_nothing_changed(conn: sqlite3.Connection, cart_id: str, stocks: dict[str, int]) -> None:
    assert {pid: stock(conn, pid) for pid in stocks} == stocks
    assert cart_status(conn, cart_id) == "OPEN"
    assert count_rows(conn, "orders") == count_rows(conn, "idempotency_keys") == 0


def test_checkout_places_order(
    client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:
    cart_id = cart_with(client, {"p-4": 3, "p-1": 2})

    response = checkout(client, cart_id, "key-1")

    assert (response.status_code, response.headers["Idempotent-Replayed"]) == (201, "false")
    order = response.json()
    assert order["order_number"] == 1
    assert [
        (i["product_id"], i["unit_price_cents"], i["line_total_cents"]) for i in order["items"]
    ] == [
        ("p-1", 7999, 15998),
        ("p-4", 999, 2997),
    ]
    assert (order["subtotal_cents"], order["discount_cents"], order["total_cents"]) == (
        18995,
        0,
        18995,
    )
    assert (stock(conn, "p-1"), stock(conn, "p-4")) == (48, 197)
    assert cart_status(conn, cart_id) == "CHECKED_OUT"
    assert gateway.charges == [18995]
    assert client.get(f"/orders/{order['id']}").json() == order


@pytest.mark.parametrize("key", [None, "", "   ", "k" * 256])
def test_idempotency_key_required(client: TestClient, key: str | None) -> None:
    response = checkout(client, cart_with(client, {"p-4": 1}), key)
    assert (response.status_code, error_code(response)) == (400, "IDEMPOTENCY_KEY_REQUIRED")


def test_cart_errors(client: TestClient) -> None:
    empty = client.post("/carts").json()["id"]
    done = cart_with(client, {"p-4": 1})
    checkout(client, done, "key-1")

    assert error_code(checkout(client, "nope", "k")) == "CART_NOT_FOUND"
    assert error_code(checkout(client, empty, "k")) == "CART_EMPTY"
    assert error_code(checkout(client, done, "key-2")) == "CART_ALREADY_CHECKED_OUT"
    assert error_code(client.get("/orders/nope")) == "ORDER_NOT_FOUND"


def test_expected_total_guard(
    client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:
    cart_id = cart_with(client, {"p-4": 2})
    assert checkout(client, cart_id, "k", {"expected_total_cents": -1}).status_code == 422

    response = checkout(client, cart_id, "k", {"expected_total_cents": 1000})

    assert (response.status_code, error_code(response)) == (409, "PRICE_CHANGED")
    assert response.json()["error"]["details"]["actual_total_cents"] == 1998
    _assert_nothing_changed(conn, cart_id, {"p-4": 200})
    assert gateway.charges == []
    assert checkout(client, cart_id, "k2", {"expected_total_cents": 1998}).status_code == 201


def test_shortage_on_any_line_changes_nothing(client: TestClient, conn: sqlite3.Connection) -> None:
    # p-1 is decremented before the shortages are found; the rollback must restore it.
    cart_id = cart_with(client, {"p-1": 2, "p-3": 3, "p-5": 1})
    set_stock(conn, "p-3", 1)
    set_stock(conn, "p-5", 0)

    response = checkout(client, cart_id, "key-1")

    assert (response.status_code, error_code(response)) == (409, "INSUFFICIENT_STOCK")
    assert response.json()["error"]["details"]["items"] == [
        {"product_id": "p-3", "requested": 3, "available": 1},
        {"product_id": "p-5", "requested": 1, "available": 0},
    ]
    _assert_nothing_changed(conn, cart_id, {"p-1": 50, "p-3": 1, "p-5": 0})


def test_order_snapshot_survives_later_price_change(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    cart_id = cart_with(client, {"p-4": 2})
    conn.execute("UPDATE products SET unit_price_cents = 1299 WHERE id = 'p-4'")
    order = checkout(client, cart_id, "key-1").json()  # charged at the new price
    conn.execute("UPDATE products SET unit_price_cents = 1500, name = 'X' WHERE id = 'p-4'")

    stored = client.get(f"/orders/{order['id']}").json()
    assert (stored["items"][0]["unit_price_cents"], stored["items"][0]["product_name"]) == (
        1299,
        "USB-C Cable",
    )
    assert stored == order


def test_retry_with_same_key_replays(
    client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:
    cart_id = cart_with(client, {"p-4": 2})
    first = checkout(client, cart_id, "retry-key")
    second = checkout(client, cart_id, "retry-key")

    assert (first.status_code, second.status_code) == (201, 200)
    assert second.headers["Idempotent-Replayed"] == "true"
    assert second.json() == first.json()
    assert stock(conn, "p-4") == 198
    assert gateway.charges == [1998]


def test_key_reuse_with_different_request_is_422(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    cart_id = cart_with(client, {"p-4": 2})
    other_cart = cart_with(client, {"p-1": 1})
    checkout(client, cart_id, "key-1")

    for response in [
        checkout(client, cart_id, "key-1", {"expected_total_cents": 1998}),
        checkout(client, other_cart, "key-1"),
    ]:
        assert (response.status_code, error_code(response)) == (422, "IDEMPOTENCY_KEY_REUSED")
    assert cart_status(conn, other_cart) == "OPEN"


def test_failed_attempt_not_stored_so_same_key_can_retry(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    cart_id = cart_with(client, {"p-3": 2})
    set_stock(conn, "p-3", 1)
    assert checkout(client, cart_id, "key-1").status_code == 409

    set_stock(conn, "p-3", 5)  # restocked
    assert checkout(client, cart_id, "key-1").status_code == 201


def test_payment_decline_rolls_back_then_retry_succeeds(
    client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:
    cart_id = cart_with(client, {"p-1": 1, "p-3": 2})
    gateway.decline = True

    response = checkout(client, cart_id, "key-1")

    assert (response.status_code, error_code(response)) == (402, "PAYMENT_FAILED")
    _assert_nothing_changed(conn, cart_id, {"p-1": 50, "p-3": 3})

    gateway.decline = False
    assert checkout(client, cart_id, "key-1").status_code == 201
    assert (stock(conn, "p-1"), stock(conn, "p-3")) == (49, 1)
