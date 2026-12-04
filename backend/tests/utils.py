import sqlite3
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import TypeVar

import httpx
from fastapi.testclient import TestClient

from app.payments import PaymentResult

T = TypeVar("T")


# Records every charge; tests flip `decline` / `crash`. Thread-safe for race tests.
@dataclass
class RecordingPaymentGateway:
    decline: bool = False
    crash: bool = False
    charges: list[int] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def charge(self, *, order_id: str, amount_cents: int, idempotency_key: str) -> PaymentResult:
        with self._lock:
            self.charges.append(amount_cents)
        if self.crash:
            raise RuntimeError("payment provider exploded")
        if self.decline:
            return PaymentResult(succeeded=False, failure_reason="card_declined")
        return PaymentResult(succeeded=True, reference=f"test_{order_id}")


def cart_with(client: TestClient, items: dict[str, int]) -> str:
    cart_id: str = client.post("/carts").json()["id"]
    for product_id, quantity in items.items():
        response = client.post(
            f"/carts/{cart_id}/items", json={"product_id": product_id, "quantity": quantity}
        )
        assert response.status_code == 201, response.text
    return cart_id


def checkout(
    client: TestClient, cart_id: str, key: str | None, body: dict[str, object] | None = None
) -> httpx.Response:
    headers = {} if key is None else {"Idempotency-Key": key}
    response: httpx.Response = client.post(f"/carts/{cart_id}/checkout", headers=headers, json=body)
    return response


def error_code(response: httpx.Response) -> str:
    return str(response.json()["error"]["code"])


def stock(conn: sqlite3.Connection, product_id: str) -> int:
    row = conn.execute("SELECT stock_quantity FROM products WHERE id = ?", (product_id,)).fetchone()
    return int(row[0])


def set_stock(conn: sqlite3.Connection, product_id: str, quantity: int) -> None:
    conn.execute("UPDATE products SET stock_quantity = ? WHERE id = ?", (quantity, product_id))


def cart_status(conn: sqlite3.Connection, cart_id: str) -> str:
    return str(conn.execute("SELECT status FROM carts WHERE id = ?", (cart_id,)).fetchone()[0])


def count_rows(conn: sqlite3.Connection, table: str) -> int:
    assert table in {"orders", "order_items", "idempotency_keys", "coupons", "carts"}
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


# Runs task(i) on `workers` threads released together by a barrier, so requests overlap.
def run_concurrently(workers: int, task: Callable[[int], T]) -> list[T]:
    barrier = threading.Barrier(workers)

    def run(index: int) -> T:
        barrier.wait()
        return task(index)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run, range(workers)))


def place_orders(client: TestClient, count: int) -> None:
    for _ in range(count):
        cart_id = cart_with(client, {"p-4": 1})
        assert checkout(client, cart_id, f"order-{cart_id}").status_code == 201


def insert_coupon(conn: sqlite3.Connection, code: str, percent: int, milestone: int = 99) -> None:
    conn.execute(
        "INSERT INTO coupons VALUES (?, ?, ?, ?, 'AVAILABLE', '2026-01-01', NULL, NULL)",
        (f"id-{code}", code, milestone, percent),
    )
