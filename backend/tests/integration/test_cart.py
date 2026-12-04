# Seed: p-1 7999c (stock 50), p-3 3499c (3), p-4 999c (200), p-6 5c (500). Max line qty 100.
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.utils import cart_with, error_code


def _add(client: TestClient, cart_id: str, product_id: str, quantity: object) -> tuple[int, str]:
    response = client.post(
        f"/carts/{cart_id}/items", json={"product_id": product_id, "quantity": quantity}
    )
    code = error_code(response) if response.status_code >= 400 else ""
    return response.status_code, code


def test_products(client: TestClient) -> None:
    assert [p["id"] for p in client.get("/products").json()] == [f"p-{i}" for i in range(1, 7)]
    assert client.get("/products/p-4").json()["unit_price_cents"] == 999


def test_new_cart_and_unknown_cart(client: TestClient) -> None:
    cart = client.post("/carts").json()
    assert (cart["status"], cart["items"], cart["subtotal_cents"]) == ("OPEN", [], 0)
    assert error_code(client.get("/carts/nope")) == "CART_NOT_FOUND"
    assert _add(client, "nope", "p-1", 1) == (404, "CART_NOT_FOUND")


def test_add_then_merge(client: TestClient) -> None:
    cart_id = client.post("/carts").json()["id"]
    assert _add(client, cart_id, "p-4", 2) == (201, "")
    assert _add(client, cart_id, "p-4", 3) == (200, "")  # merged
    assert _add(client, cart_id, "p-1", 1) == (201, "")

    cart = client.get(f"/carts/{cart_id}").json()
    assert [(i["product_id"], i["quantity"]) for i in cart["items"]] == [("p-1", 1), ("p-4", 5)]
    assert cart["subtotal_cents"] == 7999 + 5 * 999


@pytest.mark.parametrize("quantity", [0, -1, 1.5, "2", None, True, 10**30, 101])
def test_invalid_quantity_is_422(client: TestClient, quantity: object) -> None:
    assert _add(client, client.post("/carts").json()["id"], "p-6", quantity) == (
        422,
        "VALIDATION_ERROR",
    )


def test_unknown_product_and_unknown_field(client: TestClient) -> None:
    cart_id = client.post("/carts").json()["id"]
    assert _add(client, cart_id, "nope", 1) == (404, "PRODUCT_NOT_FOUND")
    extra = client.post(
        f"/carts/{cart_id}/items", json={"product_id": "p-1", "quantity": 1, "x": 1}
    )
    assert extra.status_code == 422


def test_stock_soft_check(client: TestClient) -> None:
    cart_id = client.post("/carts").json()["id"]
    response = client.post(f"/carts/{cart_id}/items", json={"product_id": "p-3", "quantity": 4})
    assert response.status_code == 409
    assert response.json()["error"]["details"]["items"] == [
        {"product_id": "p-3", "requested": 4, "available": 3}
    ]


def test_merge_rechecks_combined_quantity(client: TestClient) -> None:
    cart_id = cart_with(client, {"p-3": 2, "p-6": 60})
    assert _add(client, cart_id, "p-3", 2) == (409, "INSUFFICIENT_STOCK")  # 4 > 3 in stock
    assert _add(client, cart_id, "p-6", 60) == (422, "VALIDATION_ERROR")  # 120 > max 100
    quantities = [i["quantity"] for i in client.get(f"/carts/{cart_id}").json()["items"]]
    assert quantities == [2, 60]


def test_carts_do_not_reserve_stock(client: TestClient) -> None:
    cart_with(client, {"p-3": 3})
    cart_with(client, {"p-3": 3})
    assert client.get("/products/p-3").json()["stock_quantity"] == 3


def test_update_and_delete(client: TestClient) -> None:
    cart_id = cart_with(client, {"p-1": 1, "p-4": 5})
    base = f"/carts/{cart_id}/items"

    assert client.patch(f"{base}/p-4", json={"quantity": 2}).json()["items"][1]["quantity"] == 2
    assert client.patch(f"{base}/p-4", json={"quantity": 0}).status_code == 422
    assert error_code(client.patch(f"{base}/p-1", json={"quantity": 51})) == "INSUFFICIENT_STOCK"
    assert error_code(client.patch(f"{base}/p-2", json={"quantity": 1})) == "CART_ITEM_NOT_FOUND"

    after_delete = client.delete(f"{base}/p-1").json()
    assert after_delete["subtotal_cents"] == 2 * 999
    assert error_code(client.delete(f"{base}/p-1")) == "CART_ITEM_NOT_FOUND"


def test_checked_out_cart_is_frozen(client: TestClient, conn: sqlite3.Connection) -> None:
    cart_id = cart_with(client, {"p-4": 1})
    conn.execute("UPDATE carts SET status = 'CHECKED_OUT' WHERE id = ?", (cart_id,))
    base = f"/carts/{cart_id}/items"

    for response in [
        client.post(base, json={"product_id": "p-1", "quantity": 1}),
        client.patch(f"{base}/p-4", json={"quantity": 2}),
        client.delete(f"{base}/p-4"),
    ]:
        assert (response.status_code, error_code(response)) == (409, "CART_NOT_OPEN")


def test_price_change_is_flagged_until_line_is_touched(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    cart_id = cart_with(client, {"p-4": 2})
    conn.execute("UPDATE products SET unit_price_cents = 1299 WHERE id = 'p-4'")

    item = client.get(f"/carts/{cart_id}").json()["items"][0]
    assert (item["price_changed"], item["unit_price_at_add_cents"]) == (True, 999)
    assert item["line_total_cents"] == 2 * 1299  # current price

    _add(client, cart_id, "p-4", 1)
    assert client.get(f"/carts/{cart_id}").json()["items"][0]["price_changed"] is False
