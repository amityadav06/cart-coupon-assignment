import sqlite3

from app.models.cart import CartLine, CartRecord, CartStatus


def insert_cart(conn: sqlite3.Connection, cart_id: str, now: str) -> None:
    conn.execute(
        "INSERT INTO carts (id, status, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (cart_id, CartStatus.OPEN, now, now),
    )


def get_cart(conn: sqlite3.Connection, cart_id: str) -> CartRecord | None:
    row = conn.execute(
        "SELECT id, status, created_at, updated_at FROM carts WHERE id = ?", (cart_id,)
    ).fetchone()
    if row is None:
        return None
    return CartRecord(row["id"], CartStatus(row["status"]), row["created_at"], row["updated_at"])


def touch_cart(conn: sqlite3.Connection, cart_id: str, now: str) -> None:
    conn.execute("UPDATE carts SET updated_at = ? WHERE id = ?", (now, cart_id))


def close_cart(conn: sqlite3.Connection, cart_id: str, now: str) -> bool:
    # I2: only an OPEN cart can be closed, so it happens at most once.
    cursor = conn.execute(
        "UPDATE carts SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
        (CartStatus.CHECKED_OUT, now, cart_id, CartStatus.OPEN),
    )
    return cursor.rowcount == 1


def get_cart_lines(conn: sqlite3.Connection, cart_id: str) -> list[CartLine]:
    # Sorted by product id: checkout decrements stock in this consistent order.
    rows = conn.execute(
        "SELECT ci.product_id, p.name, ci.quantity, ci.unit_price_at_add_cents, "
        "p.unit_price_cents, p.stock_quantity "
        "FROM cart_items ci JOIN products p ON p.id = ci.product_id "
        "WHERE ci.cart_id = ? ORDER BY ci.product_id",
        (cart_id,),
    ).fetchall()
    return [CartLine(*row) for row in rows]


def get_line_quantity(conn: sqlite3.Connection, cart_id: str, product_id: str) -> int | None:
    row = conn.execute(
        "SELECT quantity FROM cart_items WHERE cart_id = ? AND product_id = ?",
        (cart_id, product_id),
    ).fetchone()
    return int(row[0]) if row else None


def upsert_line(
    conn: sqlite3.Connection, cart_id: str, product_id: str, quantity: int, unit_price: int
) -> None:
    conn.execute(
        "INSERT INTO cart_items (cart_id, product_id, quantity, unit_price_at_add_cents) "
        "VALUES (?, ?, ?, ?) ON CONFLICT (cart_id, product_id) DO UPDATE SET "
        "quantity = excluded.quantity, unit_price_at_add_cents = excluded.unit_price_at_add_cents",
        (cart_id, product_id, quantity, unit_price),
    )


def delete_line(conn: sqlite3.Connection, cart_id: str, product_id: str) -> bool:
    cursor = conn.execute(
        "DELETE FROM cart_items WHERE cart_id = ? AND product_id = ?", (cart_id, product_id)
    )
    return cursor.rowcount == 1
