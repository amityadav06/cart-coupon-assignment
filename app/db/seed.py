"""Demo product catalogue, inserted on startup without overwriting existing data."""

import logging
import sqlite3
from dataclasses import dataclass

from app.db.transaction import write_transaction

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SeedProduct:
    """One catalogue entry to insert if absent."""

    id: str
    name: str
    unit_price_cents: int
    stock_quantity: int


SEED_PRODUCTS: tuple[SeedProduct, ...] = (
    SeedProduct("p-1", "Mechanical Keyboard", 7999, 50),
    SeedProduct("p-2", "Wireless Mouse", 2499, 100),
    # Very low stock: exercises oversell protection and INSUFFICIENT_STOCK.
    SeedProduct("p-3", "Limited Edition Desk Mat", 3499, 3),
    # Awkward price: 10% of 999 is 99.9, so it exercises half-up rounding.
    SeedProduct("p-4", "USB-C Cable", 999, 200),
    SeedProduct("p-5", "Laptop Stand", 4550, 25),
    # Tiny price: 10% of 5 cents is 0.5, the exact rounding boundary.
    SeedProduct("p-6", "Sticker", 5, 500),
)


def seed_products(conn: sqlite3.Connection) -> int:
    """Insert any seed product whose id is missing. Returns how many were inserted.

    `ON CONFLICT DO NOTHING` makes this idempotent: restarting the app never resets
    stock or prices that have changed since the first run.
    """
    inserted = 0
    with write_transaction(conn):
        for product in SEED_PRODUCTS:
            cursor = conn.execute(
                "INSERT INTO products (id, name, unit_price_cents, stock_quantity) "
                "VALUES (?, ?, ?, ?) ON CONFLICT (id) DO NOTHING",
                (product.id, product.name, product.unit_price_cents, product.stock_quantity),
            )
            inserted += cursor.rowcount
    logger.info("seed_completed inserted=%d", inserted)
    return inserted
