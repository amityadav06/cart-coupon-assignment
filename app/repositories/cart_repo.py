"""SQL for carts and cart_items. No business decisions here."""

import sqlite3

from app.domain.enums import CartStatus
from app.domain.models import Cart, CartLine, CartLineWithProduct


def insert_cart(conn: sqlite3.Connection, cart: Cart) -> None:
    """Persist a new cart header."""
    conn.execute(
        "INSERT INTO carts (id, status, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (cart.id, cart.status, cart.created_at, cart.updated_at),
    )


def get_cart(conn: sqlite3.Connection, cart_id: str) -> Cart | None:
    """Load a cart header, or None if it does not exist."""
    row = conn.execute(
        "SELECT id, status, created_at, updated_at FROM carts WHERE id = ?", (cart_id,)
    ).fetchone()
    if row is None:
        return None
    return Cart(
        id=row["id"],
        status=CartStatus(row["status"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def touch_cart(conn: sqlite3.Connection, cart_id: str, updated_at: str) -> None:
    """Record that the cart's contents changed."""
    conn.execute("UPDATE carts SET updated_at = ? WHERE id = ?", (updated_at, cart_id))


def mark_checked_out(conn: sqlite3.Connection, cart_id: str, updated_at: str) -> bool:
    """Move an OPEN cart to CHECKED_OUT. Returns False if it was not OPEN.

    I2: conditional on status, so a cart can be closed exactly once even if the
    service-level status check were bypassed.
    """
    cursor = conn.execute(
        "UPDATE carts SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
        (CartStatus.CHECKED_OUT, updated_at, cart_id, CartStatus.OPEN),
    )
    return cursor.rowcount == 1


def get_line(conn: sqlite3.Connection, cart_id: str, product_id: str) -> CartLine | None:
    """Load one cart line, or None if the product is not in the cart."""
    row = conn.execute(
        "SELECT cart_id, product_id, quantity, unit_price_at_add_cents "
        "FROM cart_items WHERE cart_id = ? AND product_id = ?",
        (cart_id, product_id),
    ).fetchone()
    if row is None:
        return None
    return CartLine(
        cart_id=row["cart_id"],
        product_id=row["product_id"],
        quantity=row["quantity"],
        unit_price_at_add_cents=row["unit_price_at_add_cents"],
    )


def insert_line(conn: sqlite3.Connection, line: CartLine) -> None:
    """Add a new product line to a cart."""
    conn.execute(
        "INSERT INTO cart_items (cart_id, product_id, quantity, unit_price_at_add_cents) "
        "VALUES (?, ?, ?, ?)",
        (line.cart_id, line.product_id, line.quantity, line.unit_price_at_add_cents),
    )


def update_line(conn: sqlite3.Connection, line: CartLine) -> None:
    """Overwrite the quantity and recorded price of an existing line."""
    conn.execute(
        "UPDATE cart_items SET quantity = ?, unit_price_at_add_cents = ? "
        "WHERE cart_id = ? AND product_id = ?",
        (line.quantity, line.unit_price_at_add_cents, line.cart_id, line.product_id),
    )


def delete_line(conn: sqlite3.Connection, cart_id: str, product_id: str) -> bool:
    """Remove a line. Returns False if there was no such line."""
    cursor = conn.execute(
        "DELETE FROM cart_items WHERE cart_id = ? AND product_id = ?", (cart_id, product_id)
    )
    return cursor.rowcount == 1


def list_lines_with_products(conn: sqlite3.Connection, cart_id: str) -> list[CartLineWithProduct]:
    """Cart lines with each product's current data, ordered by product id.

    Sorted by product id so every caller (including checkout, which decrements stock in
    this order) touches products in one consistent order.
    """
    rows = conn.execute(
        "SELECT ci.product_id, p.name AS product_name, ci.quantity, "
        "ci.unit_price_at_add_cents, p.unit_price_cents AS current_unit_price_cents, "
        "p.stock_quantity AS current_stock_quantity "
        "FROM cart_items ci JOIN products p ON p.id = ci.product_id "
        "WHERE ci.cart_id = ? ORDER BY ci.product_id",
        (cart_id,),
    ).fetchall()
    return [
        CartLineWithProduct(
            product_id=row["product_id"],
            product_name=row["product_name"],
            quantity=row["quantity"],
            unit_price_at_add_cents=row["unit_price_at_add_cents"],
            current_unit_price_cents=row["current_unit_price_cents"],
            current_stock_quantity=row["current_stock_quantity"],
        )
        for row in rows
    ]
