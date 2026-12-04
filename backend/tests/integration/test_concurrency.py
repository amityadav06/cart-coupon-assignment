# Real races: requests released together, each with its own DB connection.
import sqlite3

from fastapi.testclient import TestClient

from tests.utils import (
    RecordingPaymentGateway,
    cart_with,
    checkout,
    count_rows,
    error_code,
    insert_coupon,
    place_orders,
    run_concurrently,
    set_stock,
    stock,
)


def test_oversell_concurrent(
    client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:  # I1: 10 buyers, 1 unit left
    carts = [cart_with(client, {"p-3": 1}) for _ in range(10)]
    set_stock(conn, "p-3", 1)

    responses = run_concurrently(10, lambda i: checkout(client, carts[i], f"key-{i}"))

    assert sorted(r.status_code for r in responses) == [201] + [409] * 9
    assert {error_code(r) for r in responses if r.status_code == 409} == {"INSUFFICIENT_STOCK"}
    assert stock(conn, "p-3") == 0
    assert len(gateway.charges) == 1


def test_concurrent_retries_with_same_key(
    client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:  # I3
    cart_id = cart_with(client, {"p-4": 2})

    responses = run_concurrently(8, lambda _: checkout(client, cart_id, "same-key"))

    assert sorted(r.status_code for r in responses) == [200] * 7 + [201]
    assert len({r.text for r in responses}) == 1
    assert stock(conn, "p-4") == 198
    assert gateway.charges == [1998]


def test_cart_checked_out_once(
    client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:  # I2: different keys, same cart
    cart_id = cart_with(client, {"p-4": 1})

    responses = run_concurrently(5, lambda i: checkout(client, cart_id, f"key-{i}"))

    assert sorted(r.status_code for r in responses) == [201] + [409] * 4
    assert {error_code(r) for r in responses if r.status_code == 409} == {
        "CART_ALREADY_CHECKED_OUT"
    }
    assert count_rows(conn, "orders") == 1
    assert len(gateway.charges) == 1


def test_coupon_double_redeem_concurrent(client: TestClient, conn: sqlite3.Connection) -> None:
    insert_coupon(conn, "RACE", 10)  # I4
    carts = [cart_with(client, {"p-4": 1}) for _ in range(5)]

    responses = run_concurrently(
        5, lambda i: checkout(client, carts[i], f"key-{i}", {"coupon_code": "RACE"})
    )

    assert sorted(r.status_code for r in responses) == [201] + [409] * 4
    assert {error_code(r) for r in responses if r.status_code == 409} == {"COUPON_ALREADY_REDEEMED"}
    assert stock(conn, "p-4") == 199


def test_concurrent_generate_creates_one_coupon(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    place_orders(client, 3)  # I6: exactly one milestone reached

    responses = run_concurrently(5, lambda _: client.post("/admin/coupons/generate"))

    assert sorted(r.status_code for r in responses) == [201] + [409] * 4
    assert count_rows(conn, "coupons") == 1


def test_cart_edit_racing_checkout_never_leaves_item_outside_order(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    # Either the edit lands first (and is in the order) or it sees CART_NOT_OPEN.
    for attempt in range(10):
        cart_id = cart_with(client, {"p-4": 1})

        def act(i: int, cart_id: str = cart_id, attempt: int = attempt) -> int:
            if i == 0:
                return checkout(client, cart_id, f"race-{attempt}").status_code
            body = {"product_id": "p-1", "quantity": 1}
            return int(client.post(f"/carts/{cart_id}/items", json=body).status_code)

        checkout_status, add_status = run_concurrently(2, act)
        assert checkout_status == 201
        assert add_status in (201, 409)
        ordered = conn.execute(
            "SELECT oi.product_id FROM order_items oi JOIN orders o ON o.id = oi.order_id "
            "WHERE o.cart_id = ? ORDER BY oi.product_id",
            (cart_id,),
        ).fetchall()
        assert [row[0] for row in ordered] == (["p-1", "p-4"] if add_status == 201 else ["p-4"])
