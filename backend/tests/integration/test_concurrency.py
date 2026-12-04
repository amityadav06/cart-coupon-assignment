# Real races: requests released together, each with its own DB connection.
import sqlite3

from fastapi.testclient import TestClient

from tests.utils import (
    RecordingPaymentGateway,
    cart_with,
    checkout,
    count_rows,
    error_code,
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
