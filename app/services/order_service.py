"""Order reads."""

import sqlite3

from app.domain.models import Order
from app.errors import OrderNotFound
from app.repositories import order_repo


def get_order(conn: sqlite3.Connection, order_id: str) -> Order:
    """The full order snapshot; raises OrderNotFound if it does not exist."""
    order = order_repo.get_order(conn, order_id)
    if order is None:
        raise OrderNotFound(order_id)
    return order
