import sqlite3

from app.schemas.product import Product

_PRODUCT_COLUMNS = "id, name, unit_price_cents, stock_quantity"


def get_product(conn: sqlite3.Connection, product_id: str) -> Product | None:
    row = conn.execute(
        f"SELECT {_PRODUCT_COLUMNS} FROM products WHERE id = ?", (product_id,)
    ).fetchone()
    return Product.model_validate(dict(row)) if row else None


def list_products(conn: sqlite3.Connection) -> list[Product]:
    rows = conn.execute(f"SELECT {_PRODUCT_COLUMNS} FROM products ORDER BY id").fetchall()
    return [Product.model_validate(dict(row)) for row in rows]


def decrement_stock(conn: sqlite3.Connection, product_id: str, qty: int) -> bool:
    # I1: the stock guard makes check-and-decrement one atomic statement, so two
    # buyers can never both take the last unit.
    cursor = conn.execute(
        "UPDATE products SET stock_quantity = stock_quantity - ? "
        "WHERE id = ? AND stock_quantity >= ?",
        (qty, product_id, qty),
    )
    return cursor.rowcount == 1
