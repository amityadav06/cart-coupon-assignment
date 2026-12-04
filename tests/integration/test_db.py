"""Database layer: connection settings, transactions, seed, and schema backstops.

The constraint tests insert bad rows directly, bypassing application code, to prove the
database itself refuses to store a state that breaks an invariant.
"""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.db.seed import SEED_PRODUCTS, seed_products
from app.db.transaction import write_transaction

NOW = "2026-01-01T00:00:00+00:00"


def _stock(conn: sqlite3.Connection, product_id: str) -> int:
    row = conn.execute("SELECT stock_quantity FROM products WHERE id = ?", (product_id,)).fetchone()
    return int(row["stock_quantity"])


def _insert_cart(conn: sqlite3.Connection, cart_id: str) -> None:
    conn.execute(
        "INSERT INTO carts (id, status, created_at, updated_at) VALUES (?, 'OPEN', ?, ?)",
        (cart_id, NOW, NOW),
    )


def test_connection_pragmas(conn: sqlite3.Connection) -> None:
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_seed_is_idempotent_and_keeps_changed_data(conn: sqlite3.Connection) -> None:
    assert conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == len(SEED_PRODUCTS)
    conn.execute("UPDATE products SET stock_quantity = 0 WHERE id = 'p-3'")

    assert seed_products(conn) == 0
    assert _stock(conn, "p-3") == 0


def test_write_transaction_rolls_back_every_write_on_error(conn: sqlite3.Connection) -> None:
    before = _stock(conn, "p-1")

    with pytest.raises(RuntimeError), write_transaction(conn):
        conn.execute("UPDATE products SET stock_quantity = stock_quantity - 1 WHERE id = 'p-1'")
        raise RuntimeError("simulated failure after a write")

    assert _stock(conn, "p-1") == before
    assert not conn.in_transaction


def test_stock_can_never_go_negative(conn: sqlite3.Connection) -> None:
    """I1 backstop: even an unguarded UPDATE cannot drive stock below zero."""
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE products SET stock_quantity = -1 WHERE id = 'p-3'")


def test_money_columns_reject_floats(conn: sqlite3.Connection) -> None:
    """I9 backstop: STRICT tables refuse non-integer cents."""
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE products SET unit_price_cents = 9.99 WHERE id = 'p-1'")


def test_order_total_must_equal_subtotal_minus_discount(conn: sqlite3.Connection) -> None:
    """I7 backstop."""
    _insert_cart(conn, "c-1")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO orders (id, order_number, cart_id, subtotal_cents, discount_cents, "
            "total_cents, created_at) VALUES ('o-1', 1, 'c-1', 1000, 100, 950, ?)",
            (NOW,),
        )


def test_cart_can_have_only_one_order(conn: sqlite3.Connection) -> None:
    """I2 backstop."""
    _insert_cart(conn, "c-1")
    insert = (
        "INSERT INTO orders (id, order_number, cart_id, subtotal_cents, discount_cents, "
        "total_cents, created_at) VALUES (?, ?, 'c-1', 100, 0, 100, ?)"
    )
    conn.execute(insert, ("o-1", 1, NOW))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insert, ("o-2", 2, NOW))


def test_one_coupon_per_milestone(conn: sqlite3.Connection) -> None:
    """I6 backstop."""
    insert = (
        "INSERT INTO coupons (id, code, milestone, discount_percent, status, created_at) "
        "VALUES (?, ?, 1, 10, 'AVAILABLE', ?)"
    )
    conn.execute(insert, ("k-1", "CODE-1", NOW))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insert, ("k-2", "CODE-2", NOW))


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
