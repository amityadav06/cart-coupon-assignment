"""Product and cart endpoints: validation, merge rules, soft stock checks, price flags.

Seed data used here: p-1 Keyboard 7999c (stock 50), p-3 Desk Mat 3499c (stock 3),
p-4 Cable 999c (stock 200), p-6 Sticker 5c (stock 500). MAX_QTY_PER_LINE is 100.
"""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.domain.enums import CartStatus


def _new_cart(client: TestClient) -> str:
    response = client.post("/carts")
    assert response.status_code == 201
    cart_id: str = response.json()["id"]
    return cart_id


def _add(client: TestClient, cart_id: str, product_id: str, quantity: object) -> dict[str, object]:
    response = client.post(
        f"/carts/{cart_id}/items", json={"product_id": product_id, "quantity": quantity}
    )
    return {"status": response.status_code, "body": response.json()}


def _error_code(response_body: object) -> str:
    assert isinstance(response_body, dict)
    code: str = response_body["error"]["code"]
    return code


def _close_cart(conn: sqlite3.Connection, cart_id: str) -> None:
    """Simulate a completed checkout (the checkout endpoint arrives in phase 4)."""
    conn.execute("UPDATE carts SET status = ? WHERE id = ?", (CartStatus.CHECKED_OUT, cart_id))


# --- products ----------------------------------------------------------------------


def test_list_and_get_products(client: TestClient) -> None:
    products = client.get("/products").json()
    assert [p["id"] for p in products] == ["p-1", "p-2", "p-3", "p-4", "p-5", "p-6"]

    response = client.get("/products/p-4")
    assert response.status_code == 200
    assert response.json() == {
        "id": "p-4",
        "name": "USB-C Cable",
        "unit_price_cents": 999,
        "stock_quantity": 200,
    }


def test_unknown_product_is_404(client: TestClient) -> None:
    response = client.get("/products/nope")
    assert response.status_code == 404
    assert _error_code(response.json()) == "PRODUCT_NOT_FOUND"


# --- create / view -----------------------------------------------------------------


def test_create_and_view_empty_cart(client: TestClient) -> None:
    cart_id = _new_cart(client)

    body = client.get(f"/carts/{cart_id}").json()
    assert body["status"] == "OPEN"
    assert body["items"] == []
    assert body["subtotal_cents"] == 0


def test_unknown_cart_is_404(client: TestClient) -> None:
    assert _error_code(client.get("/carts/nope").json()) == "CART_NOT_FOUND"
    result = _add(client, "nope", "p-1", 1)
    assert result["status"] == 404
    assert _error_code(result["body"]) == "CART_NOT_FOUND"


# --- add / merge -------------------------------------------------------------------


def test_add_new_line_is_201_and_merge_is_200(client: TestClient) -> None:
    cart_id = _new_cart(client)

    first = _add(client, cart_id, "p-4", 2)
    second = _add(client, cart_id, "p-4", 3)

    assert first["status"] == 201
    assert second["status"] == 200
    body = client.get(f"/carts/{cart_id}").json()
    assert len(body["items"]) == 1
    assert body["items"][0]["quantity"] == 5
    assert body["items"][0]["line_total_cents"] == 5 * 999
    assert body["subtotal_cents"] == 5 * 999


def test_cart_subtotal_sums_lines(client: TestClient) -> None:
    cart_id = _new_cart(client)
    _add(client, cart_id, "p-1", 2)
    _add(client, cart_id, "p-4", 3)

    body = client.get(f"/carts/{cart_id}").json()
    assert [item["product_id"] for item in body["items"]] == ["p-1", "p-4"]
    assert body["subtotal_cents"] == 2 * 7999 + 3 * 999


def test_add_unknown_product_is_404(client: TestClient) -> None:
    result = _add(client, _new_cart(client), "nope", 1)
    assert result["status"] == 404
    assert _error_code(result["body"]) == "PRODUCT_NOT_FOUND"


@pytest.mark.parametrize("quantity", [0, -1, 1.5, "2", None, True, 10**30, 101])
def test_invalid_quantity_is_422(client: TestClient, quantity: object) -> None:
    result = _add(client, _new_cart(client), "p-6", quantity)

    assert result["status"] == 422
    assert _error_code(result["body"]) == "VALIDATION_ERROR"


def test_unknown_fields_are_rejected(client: TestClient) -> None:
    response = client.post(
        f"/carts/{_new_cart(client)}/items",
        json={"product_id": "p-1", "quantity": 1, "price_cents": 1},
    )
    assert response.status_code == 422


def test_adding_more_than_stock_is_409_with_details(client: TestClient) -> None:
    result = _add(client, _new_cart(client), "p-3", 4)

    assert result["status"] == 409
    body = result["body"]
    assert isinstance(body, dict)
    assert body["error"]["code"] == "INSUFFICIENT_STOCK"
    assert body["error"]["details"]["items"] == [
        {"product_id": "p-3", "requested": 4, "available": 3}
    ]


def test_merge_rechecks_combined_quantity_against_stock(client: TestClient) -> None:
    cart_id = _new_cart(client)
    assert _add(client, cart_id, "p-3", 2)["status"] == 201

    result = _add(client, cart_id, "p-3", 2)  # 2 + 2 = 4 > 3 in stock

    assert result["status"] == 409
    assert client.get(f"/carts/{cart_id}").json()["items"][0]["quantity"] == 2


def test_merge_rechecks_combined_quantity_against_line_limit(client: TestClient) -> None:
    cart_id = _new_cart(client)
    _add(client, cart_id, "p-6", 60)

    result = _add(client, cart_id, "p-6", 60)  # 120 > MAX_QTY_PER_LINE (100)

    assert result["status"] == 422
    assert client.get(f"/carts/{cart_id}").json()["items"][0]["quantity"] == 60


def test_cart_does_not_reserve_stock(client: TestClient) -> None:
    """Two carts may both hold the last units; checkout decides who gets them."""
    for _ in range(2):
        assert _add(client, _new_cart(client), "p-3", 3)["status"] == 201
    assert client.get("/products/p-3").json()["stock_quantity"] == 3


# --- update / delete -----------------------------------------------------------------


def test_update_sets_quantity(client: TestClient) -> None:
    cart_id = _new_cart(client)
    _add(client, cart_id, "p-4", 5)

    response = client.patch(f"/carts/{cart_id}/items/p-4", json={"quantity": 2})

    assert response.status_code == 200
    assert response.json()["items"][0]["quantity"] == 2


def test_update_to_zero_is_422(client: TestClient) -> None:
    cart_id = _new_cart(client)
    _add(client, cart_id, "p-4", 1)

    response = client.patch(f"/carts/{cart_id}/items/p-4", json={"quantity": 0})
    assert response.status_code == 422


def test_update_above_stock_is_409(client: TestClient) -> None:
    cart_id = _new_cart(client)
    _add(client, cart_id, "p-3", 1)

    response = client.patch(f"/carts/{cart_id}/items/p-3", json={"quantity": 4})
    assert response.status_code == 409
    assert _error_code(response.json()) == "INSUFFICIENT_STOCK"


def test_update_missing_line_is_404(client: TestClient) -> None:
    response = client.patch(f"/carts/{_new_cart(client)}/items/p-1", json={"quantity": 1})
    assert response.status_code == 404
    assert _error_code(response.json()) == "CART_ITEM_NOT_FOUND"


def test_delete_line_returns_updated_cart(client: TestClient) -> None:
    cart_id = _new_cart(client)
    _add(client, cart_id, "p-1", 1)
    _add(client, cart_id, "p-4", 1)

    response = client.delete(f"/carts/{cart_id}/items/p-1")

    assert response.status_code == 200
    assert [item["product_id"] for item in response.json()["items"]] == ["p-4"]
    assert response.json()["subtotal_cents"] == 999


def test_delete_missing_line_is_404(client: TestClient) -> None:
    response = client.delete(f"/carts/{_new_cart(client)}/items/p-1")
    assert response.status_code == 404
    assert _error_code(response.json()) == "CART_ITEM_NOT_FOUND"


# --- checked-out carts are frozen ------------------------------------------------------


def test_checked_out_cart_cannot_be_modified(client: TestClient, conn: sqlite3.Connection) -> None:
    cart_id = _new_cart(client)
    _add(client, cart_id, "p-4", 1)
    _close_cart(conn, cart_id)

    responses = [
        client.post(f"/carts/{cart_id}/items", json={"product_id": "p-1", "quantity": 1}),
        client.patch(f"/carts/{cart_id}/items/p-4", json={"quantity": 2}),
        client.delete(f"/carts/{cart_id}/items/p-4"),
    ]

    for response in responses:
        assert response.status_code == 409
        assert _error_code(response.json()) == "CART_NOT_OPEN"
    assert client.get(f"/carts/{cart_id}").json()["items"][0]["quantity"] == 1


# --- price changes -------------------------------------------------------------------------


def test_price_change_after_add_is_flagged_and_cart_uses_current_price(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    cart_id = _new_cart(client)
    _add(client, cart_id, "p-4", 2)
    conn.execute("UPDATE products SET unit_price_cents = 1299 WHERE id = 'p-4'")

    item = client.get(f"/carts/{cart_id}").json()["items"][0]

    assert item["price_changed"] is True
    assert item["unit_price_at_add_cents"] == 999
    assert item["unit_price_cents"] == 1299
    assert item["line_total_cents"] == 2 * 1299


def test_re_adding_after_price_change_clears_the_flag(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    cart_id = _new_cart(client)
    _add(client, cart_id, "p-4", 1)
    conn.execute("UPDATE products SET unit_price_cents = 1299 WHERE id = 'p-4'")

    result = _add(client, cart_id, "p-4", 1)

    body = result["body"]
    assert isinstance(body, dict)
    item = body["items"][0]
    assert item["price_changed"] is False
    assert item["unit_price_at_add_cents"] == 1299
