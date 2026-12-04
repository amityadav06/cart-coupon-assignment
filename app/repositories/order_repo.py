"""SQL for orders and order_items. No business decisions here."""

import sqlite3

from app.domain.models import Order, OrderItem


def next_order_number(conn: sqlite3.Connection) -> int:
    """The next sequential order number (1, 2, 3, ...).

    Safe because callers hold the write lock (BEGIN IMMEDIATE); `order_number UNIQUE`
    is the backstop if that ever stops being true.
    """
    row = conn.execute("SELECT COALESCE(MAX(order_number), 0) + 1 FROM orders").fetchone()
    return int(row[0])


def insert_order(conn: sqlite3.Connection, order: Order) -> None:
    """Persist an order header and its item snapshots."""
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
            order.coupon_id,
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
                item.product_id,
                item.product_name,
                item.unit_price_cents,
                item.quantity,
                item.line_total_cents,
            )
            for item in order.items
        ],
    )


def get_order(conn: sqlite3.Connection, order_id: str) -> Order | None:
    """Load an order with its items and the redeemed coupon's code, or None."""
    row = conn.execute(
        "SELECT o.id, o.order_number, o.cart_id, o.subtotal_cents, o.discount_cents, "
        "o.total_cents, o.coupon_id, c.code AS coupon_code, o.coupon_percent_applied, "
        "o.created_at "
        "FROM orders o LEFT JOIN coupons c ON c.id = o.coupon_id WHERE o.id = ?",
        (order_id,),
    ).fetchone()
    if row is None:
        return None
    return Order(
        id=row["id"],
        order_number=row["order_number"],
        cart_id=row["cart_id"],
        items=_get_items(conn, order_id),
        subtotal_cents=row["subtotal_cents"],
        discount_cents=row["discount_cents"],
        total_cents=row["total_cents"],
        coupon_id=row["coupon_id"],
        coupon_code=row["coupon_code"],
        coupon_percent_applied=row["coupon_percent_applied"],
        created_at=row["created_at"],
    )


def count_orders(conn: sqlite3.Connection) -> int:
    """Number of successfully placed orders (failed checkouts never create a row)."""
    return int(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0])


def _get_items(conn: sqlite3.Connection, order_id: str) -> tuple[OrderItem, ...]:
    rows = conn.execute(
        "SELECT product_id, product_name, unit_price_cents, quantity, line_total_cents "
        "FROM order_items WHERE order_id = ? ORDER BY product_id",
        (order_id,),
    ).fetchall()
    return tuple(
        OrderItem(
            product_id=row["product_id"],
            product_name=row["product_name"],
            unit_price_cents=row["unit_price_cents"],
            quantity=row["quantity"],
            line_total_cents=row["line_total_cents"],
        )
        for row in rows
    )
