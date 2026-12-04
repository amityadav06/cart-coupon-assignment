"""Shared helpers for integration tests: build carts, check out, inspect the database."""

import sqlite3
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

import httpx
from fastapi.testclient import TestClient

T = TypeVar("T")

_COUNTABLE_TABLES = frozenset({"orders", "order_items", "idempotency_keys", "coupons", "carts"})


def new_cart(client: TestClient) -> str:
    """Create a cart and return its id."""
    response = client.post("/carts")
    assert response.status_code == 201, response.text
    cart_id: str = response.json()["id"]
    return cart_id


def cart_with(client: TestClient, items: dict[str, int]) -> str:
    """Create a cart holding `{product_id: quantity}`."""
    cart_id = new_cart(client)
    for product_id, quantity in items.items():
        response = client.post(
            f"/carts/{cart_id}/items", json={"product_id": product_id, "quantity": quantity}
        )
        assert response.status_code == 201, response.text
    return cart_id


def checkout(
    client: TestClient,
    cart_id: str,
    key: str | None,
    body: dict[str, object] | None = None,
) -> httpx.Response:
    """POST a checkout, with the Idempotency-Key header unless `key` is None."""
    headers = {} if key is None else {"Idempotency-Key": key}
    response: httpx.Response = client.post(f"/carts/{cart_id}/checkout", headers=headers, json=body)
    return response


def error_code(response: httpx.Response) -> str:
    """The machine-readable error code of an error response."""
    code: str = response.json()["error"]["code"]
    return code


def stock(conn: sqlite3.Connection, product_id: str) -> int:
    """Current stock of a product."""
    row = conn.execute("SELECT stock_quantity FROM products WHERE id = ?", (product_id,)).fetchone()
    return int(row[0])


def set_stock(conn: sqlite3.Connection, product_id: str, quantity: int) -> None:
    """Change stock behind the API's back (simulates other sales or restocking)."""
    conn.execute("UPDATE products SET stock_quantity = ? WHERE id = ?", (quantity, product_id))


def cart_status(conn: sqlite3.Connection, cart_id: str) -> str:
    """Current status of a cart."""
    row = conn.execute("SELECT status FROM carts WHERE id = ?", (cart_id,)).fetchone()
    return str(row[0])


def count_rows(conn: sqlite3.Connection, table: str) -> int:
    """Row count of one of a fixed set of tables."""
    assert table in _COUNTABLE_TABLES, table  # table names cannot be bound parameters
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def run_concurrently(workers: int, task: Callable[[int], T]) -> list[T]:
    """Run `task(i)` on `workers` threads that all start at the same instant.

    The barrier releases every thread together, so the requests genuinely overlap
    instead of trickling in one after another.
    """
    barrier = threading.Barrier(workers)

    def run(index: int) -> T:
        barrier.wait()
        return task(index)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run, range(workers)))
