import sqlite3

from app.models.order import IdempotencyRecord
from app.schemas.order import Order, OrderItem


def next_order_number(conn: sqlite3.Connection) -> int:
    # Safe under the write lock; order_number UNIQUE is the backstop.
    return int(conn.execute("SELECT COALESCE(MAX(order_number), 0) + 1 FROM orders").fetchone()[0])


def count_orders(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0])


def insert_order(conn: sqlite3.Connection, order: Order, coupon_id: str | None) -> None:
    conn.execute(
        "INSERT INTO orders (id, order_number, cart_id, subtotal_cents, discount_cents, "
        "total_cents, coupon_id, coupon_percent_applied, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            order.id,
            order.order_number,
            order.cart_id,
            order.subtotal_cents,
            order.discount_cents,
            order.total_cents,
            coupon_id,
            order.coupon_percent_applied,
            order.created_at,
        ),
    )
    conn.executemany(
        "INSERT INTO order_items (order_id, product_id, product_name, unit_price_cents, "
        "quantity, line_total_cents) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (
                order.id,
                i.product_id,
                i.product_name,
                i.unit_price_cents,
                i.quantity,
                i.line_total_cents,
            )
            for i in order.items
        ],
    )


def get_order(conn: sqlite3.Connection, order_id: str) -> Order | None:
    row = conn.execute(
        "SELECT o.id, o.order_number, o.cart_id, o.subtotal_cents, o.discount_cents, "
        "o.total_cents, c.code AS coupon_code, o.coupon_percent_applied, o.created_at "
        "FROM orders o LEFT JOIN coupons c ON c.id = o.coupon_id WHERE o.id = ?",
        (order_id,),
    ).fetchone()
    if row is None:
        return None
    items = conn.execute(
        "SELECT product_id, product_name, unit_price_cents, quantity, line_total_cents "
        "FROM order_items WHERE order_id = ? ORDER BY product_id",
        (order_id,),
    ).fetchall()
    return Order(**dict(row), items=[OrderItem.model_validate(dict(item)) for item in items])


def get_idempotency(conn: sqlite3.Connection, key: str) -> IdempotencyRecord | None:
    row = conn.execute(
        "SELECT request_hash, order_id FROM idempotency_keys WHERE key = ?", (key,)
    ).fetchone()
    return IdempotencyRecord(row["request_hash"], row["order_id"]) if row else None


def insert_idempotency(
    conn: sqlite3.Connection, key: str, request_hash: str, order_id: str, now: str
) -> None:
    conn.execute(
        "INSERT INTO idempotency_keys (key, request_hash, order_id, created_at) "
        "VALUES (?, ?, ?, ?)",
        (key, request_hash, order_id, now),
    )
