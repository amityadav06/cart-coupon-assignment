"""SQL for the products table. No business decisions here."""

import sqlite3

from app.domain.models import Product

_PRODUCT_COLUMNS = "id, name, unit_price_cents, stock_quantity"


def get_product(conn: sqlite3.Connection, product_id: str) -> Product | None:
    """Load one product, or None if it does not exist."""
    row = conn.execute(
        f"SELECT {_PRODUCT_COLUMNS} FROM products WHERE id = ?", (product_id,)
    ).fetchone()
    return None if row is None else _to_product(row)


def list_products(conn: sqlite3.Connection) -> list[Product]:
    """All products, ordered by id for stable output."""
    rows = conn.execute(f"SELECT {_PRODUCT_COLUMNS} FROM products ORDER BY id").fetchall()
    return [_to_product(row) for row in rows]


def _to_product(row: sqlite3.Row) -> Product:
    return Product(
        id=row["id"],
        name=row["name"],
        unit_price_cents=row["unit_price_cents"],
        stock_quantity=row["stock_quantity"],
    )
