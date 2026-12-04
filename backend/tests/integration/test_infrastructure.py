# Database setup, schema backstops, error model and busy handling.
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.database import init_db, write_transaction
from app.main import create_app
from tests.utils import RecordingPaymentGateway, cart_with, checkout, count_rows, stock

NOW = "2026-01-01T00:00:00+00:00"
ORDER_SQL = (
    "INSERT INTO orders (id, order_number, cart_id, subtotal_cents, discount_cents, "
    "total_cents, created_at) VALUES (?, ?, 'c-1', ?, ?, ?, ?)"
)


def _insert_cart(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO carts VALUES ('c-1', 'OPEN', ?, ?)", (NOW, NOW))


def test_pragmas(conn: sqlite3.Connection) -> None:
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_reseed_keeps_changed_data(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE products SET stock_quantity = 0 WHERE id = 'p-3'")
    init_db(conn, seed=True)
    assert stock(conn, "p-3") == 0
    assert conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 6


def test_write_transaction_rolls_back_on_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(RuntimeError), write_transaction(conn):
        conn.execute("UPDATE products SET stock_quantity = 0 WHERE id = 'p-1'")
        raise RuntimeError("boom")
    assert stock(conn, "p-1") == 50


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE products SET stock_quantity = -1 WHERE id = 'p-3'",  # I1
        "UPDATE products SET unit_price_cents = 9.99 WHERE id = 'p-1'",  # I9 (STRICT)
    ],
)
def test_product_constraints(conn: sqlite3.Connection, sql: str) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)


def test_order_constraints(conn: sqlite3.Connection) -> None:
    _insert_cart(conn)
    with pytest.raises(sqlite3.IntegrityError):  # I7: total = subtotal - discount
        conn.execute(ORDER_SQL, ("o-1", 1, 1000, 100, 950, NOW))
    conn.execute(ORDER_SQL, ("o-1", 1, 100, 0, 100, NOW))
    with pytest.raises(sqlite3.IntegrityError):  # I2: one order per cart
        conn.execute(ORDER_SQL, ("o-2", 2, 100, 0, 100, NOW))


def test_one_coupon_per_milestone(conn: sqlite3.Connection) -> None:  # I6
    sql = "INSERT INTO coupons VALUES (?, ?, 1, 10, 'AVAILABLE', ?, NULL, NULL)"
    conn.execute(sql, ("k-1", "A", NOW))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, ("k-2", "B", NOW))


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}


def test_domain_error_shape(client: TestClient) -> None:
    response = client.get("/products/nope", headers={"X-Request-ID": "req-1"})
    assert response.status_code == 404
    assert response.headers["X-Request-ID"] == "req-1"
    assert response.json() == {
        "error": {
            "code": "PRODUCT_NOT_FOUND",
            "message": "Product not found.",
            "details": {"product_id": "nope"},
            "request_id": "req-1",
        }
    }


def test_validation_and_framework_errors_use_same_shape(client: TestClient) -> None:
    cart_id = client.post("/carts").json()["id"]
    malformed = client.post(
        f"/carts/{cart_id}/items", content=b"{nope", headers={"Content-Type": "application/json"}
    )
    unknown_route = client.get("/nope")
    assert (malformed.status_code, malformed.json()["error"]["code"]) == (422, "VALIDATION_ERROR")
    assert (unknown_route.status_code, unknown_route.json()["error"]["code"]) == (404, "NOT_FOUND")


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "bad id level=ERROR"})
    assert len(response.headers["X-Request-ID"]) == 36


@pytest.fixture
def impatient_client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(database_path=tmp_path / "test.db", db_busy_timeout_ms=100)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_lock_timeout_returns_503_with_retry_after(
    impatient_client: TestClient, tmp_path: Path
) -> None:
    holder = sqlite3.connect(tmp_path / "test.db", isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")  # another writer holds the lock
    try:
        response = impatient_client.post("/carts")
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "1"
    assert response.json()["error"]["code"] == "SERVICE_BUSY"


def test_unexpected_error_is_generic_500_and_rolls_back(
    lenient_client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:
    cart_id = cart_with(lenient_client, {"p-1": 1})
    gateway.crash = True

    response = checkout(lenient_client, cart_id, "key-1")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "exploded" not in response.text and "Traceback" not in response.text
    assert stock(conn, "p-1") == 50  # I5: a bug mid-checkout still undoes everything
    assert count_rows(conn, "orders") == 0
