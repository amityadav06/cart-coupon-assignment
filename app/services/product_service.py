"""Product catalogue reads."""

import sqlite3

from app.domain.models import Product
from app.errors import ProductNotFound
from app.repositories import product_repo


def list_products(conn: sqlite3.Connection) -> list[Product]:
    """All products with current price and stock."""
    return product_repo.list_products(conn)


def get_product(conn: sqlite3.Connection, product_id: str) -> Product:
    """One product; raises ProductNotFound if it does not exist."""
    product = product_repo.get_product(conn, product_id)
    if product is None:
        raise ProductNotFound(product_id)
    return product
