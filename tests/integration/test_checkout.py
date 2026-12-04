"""Checkout happy path, validation, and the rules that make a failed checkout harmless.

Seed: p-1 Keyboard 7999c (50), p-3 Desk Mat 3499c (3), p-4 Cable 999c (200),
p-5 Laptop Stand 4550c (25).
"""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.fakes import RecordingPaymentGateway
from tests.integration.helpers import (
    cart_status,
    cart_with,
    checkout,
    count_rows,
    error_code,
    new_cart,
    set_stock,
    stock,
)


def test_checkout_places_order_and_snapshots_lines(
    client: TestClient, conn: sqlite3.Connection, payment_gateway: RecordingPaymentGateway
) -> None:
    cart_id = cart_with(client, {"p-4": 3, "p-1": 2})

    response = checkout(client, cart_id, "key-1")

    assert response.status_code == 201
    assert response.headers["Idempotent-Replayed"] == "false"
    order = response.json()
    assert order["order_number"] == 1
    assert order["cart_id"] == cart_id
    assert order["items"] == [
        {
            "product_id": "p-1",
            "product_name": "Mechanical Keyboard",
            "unit_price_cents": 7999,
            "quantity": 2,
            "line_total_cents": 15998,
        },
        {
            "product_id": "p-4",
            "product_name": "USB-C Cable",
            "unit_price_cents": 999,
            "quantity": 3,
            "line_total_cents": 2997,
        },
    ]
    assert (order["subtotal_cents"], order["discount_cents"], order["total_cents"]) == (
        18995,
        0,
        18995,
    )
    assert order["coupon_code"] is None
    assert (stock(conn, "p-1"), stock(conn, "p-4")) == (48, 197)
    assert cart_status(conn, cart_id) == "CHECKED_OUT"
    assert payment_gateway.charges == [18995]
    assert client.get(f"/orders/{order['id']}").json() == order


def test_order_numbers_count_successful_orders(client: TestClient) -> None:
    first = checkout(client, cart_with(client, {"p-4": 1}), "key-1").json()
    second = checkout(client, cart_with(client, {"p-4": 1}), "key-2").json()

    assert (first["order_number"], second["order_number"]) == (1, 2)


@pytest.mark.parametrize("key", [None, "", "   ", "k" * 256])
def test_missing_or_invalid_idempotency_key_is_400(
    client: TestClient, conn: sqlite3.Connection, key: str | None
) -> None:
    cart_id = cart_with(client, {"p-4": 1})

    response = checkout(client, cart_id, key)

    assert response.status_code == 400
    assert error_code(response) == "IDEMPOTENCY_KEY_REQUIRED"
    assert count_rows(conn, "orders") == 0


def test_unknown_cart_is_404(client: TestClient) -> None:
    response = checkout(client, "nope", "key-1")
    assert response.status_code == 404
    assert error_code(response) == "CART_NOT_FOUND"


def test_empty_cart_is_422(client: TestClient) -> None:
    response = checkout(client, new_cart(client), "key-1")
    assert response.status_code == 422
    assert error_code(response) == "CART_EMPTY"


def test_checked_out_cart_with_new_key_is_409(client: TestClient) -> None:
    cart_id = cart_with(client, {"p-4": 1})
    assert checkout(client, cart_id, "key-1").status_code == 201

    response = checkout(client, cart_id, "key-2")

    assert response.status_code == 409
    assert error_code(response) == "CART_ALREADY_CHECKED_OUT"


@pytest.mark.parametrize("body", [{"expected_total_cents": "abc"}, {"expected_total_cents": -1}])
def test_invalid_checkout_body_is_422(client: TestClient, body: dict[str, object]) -> None:
    response = checkout(client, cart_with(client, {"p-4": 1}), "key-1", body)
    assert response.status_code == 422
    assert error_code(response) == "VALIDATION_ERROR"


def test_matching_expected_total_succeeds(client: TestClient) -> None:
    cart_id = cart_with(client, {"p-4": 2})
    response = checkout(client, cart_id, "key-1", {"expected_total_cents": 1998})
    assert response.status_code == 201


def test_expected_total_mismatch_is_409_without_side_effects(
    client: TestClient, conn: sqlite3.Connection, payment_gateway: RecordingPaymentGateway
) -> None:
    cart_id = cart_with(client, {"p-4": 2})

    response = checkout(client, cart_id, "key-1", {"expected_total_cents": 1000})

    assert response.status_code == 409
    assert error_code(response) == "PRICE_CHANGED"
    assert response.json()["error"]["details"] == {
        "expected_total_cents": 1000,
        "actual_total_cents": 1998,
    }
    assert stock(conn, "p-4") == 200
    assert cart_status(conn, cart_id) == "OPEN"
    assert count_rows(conn, "orders") == 0
    assert payment_gateway.charges == []


def test_insufficient_stock_lists_every_failing_line_and_changes_nothing(
    client: TestClient, conn: sqlite3.Connection, payment_gateway: RecordingPaymentGateway
) -> None:
    """p-1 sorts first and is decremented before the shortages are found; the rollback
    must restore it (I5: all or nothing, no partial orders)."""
    cart_id = cart_with(client, {"p-1": 2, "p-3": 3, "p-5": 1})
    set_stock(conn, "p-3", 1)
    set_stock(conn, "p-5", 0)

    response = checkout(client, cart_id, "key-1")

    assert response.status_code == 409
    assert error_code(response) == "INSUFFICIENT_STOCK"
    assert response.json()["error"]["details"]["items"] == [
        {"product_id": "p-3", "requested": 3, "available": 1},
        {"product_id": "p-5", "requested": 1, "available": 0},
    ]
    assert (stock(conn, "p-1"), stock(conn, "p-3"), stock(conn, "p-5")) == (50, 1, 0)
    assert cart_status(conn, cart_id) == "OPEN"
    assert count_rows(conn, "orders") == 0
    assert payment_gateway.charges == []


def test_price_change_after_add_charges_new_price_and_snapshot_survives_later_changes(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    cart_id = cart_with(client, {"p-4": 2})
    conn.execute("UPDATE products SET unit_price_cents = 1299 WHERE id = 'p-4'")
    assert client.get(f"/carts/{cart_id}").json()["items"][0]["price_changed"] is True

    order = checkout(client, cart_id, "key-1").json()
    conn.execute("UPDATE products SET unit_price_cents = 1500, name = 'Renamed' WHERE id = 'p-4'")

    stored = client.get(f"/orders/{order['id']}").json()
    assert stored["items"][0]["unit_price_cents"] == 1299
    assert stored["items"][0]["product_name"] == "USB-C Cable"
    assert stored["total_cents"] == 2598
    assert stored == order


def test_unknown_order_is_404(client: TestClient) -> None:
    response = client.get("/orders/nope")
    assert response.status_code == 404
    assert error_code(response) == "ORDER_NOT_FOUND"
