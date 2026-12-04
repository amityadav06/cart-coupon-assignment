# Every cart mutation runs in a write transaction and re-checks the cart is OPEN
# inside it, so it is serialised with checkout. Carts never reserve stock.
import logging
import sqlite3
from typing import NamedTuple

from app.core.errors import DomainError, ErrorCode
from app.db.database import read_transaction, write_transaction
from app.models.cart import CartRecord, CartStatus
from app.pricing import price
from app.repositories import cart as cart_repo
from app.repositories import product as product_repo
from app.schemas.cart import Cart, CartItem
from app.schemas.product import Product
from app.utils import new_id, utc_now

logger = logging.getLogger(__name__)


class AddItemResult(NamedTuple):
    cart: Cart
    created: bool  # False when merged into an existing line


def get_product(conn: sqlite3.Connection, product_id: str) -> Product:
    product = product_repo.get_product(conn, product_id)
    if product is None:
        raise DomainError(ErrorCode.PRODUCT_NOT_FOUND, "Product not found.", product_id=product_id)
    return product


def create_cart(conn: sqlite3.Connection) -> Cart:
    cart_id = new_id()
    with write_transaction(conn):
        cart_repo.insert_cart(conn, cart_id, utc_now())
        cart = _view(conn, cart_id)
    logger.info("cart_created cart_id=%s", cart_id)
    return cart


def get_cart(conn: sqlite3.Connection, cart_id: str) -> Cart:
    with read_transaction(conn):
        return _view(conn, cart_id)


def add_item(
    conn: sqlite3.Connection, cart_id: str, product_id: str, quantity: int, max_qty: int
) -> AddItemResult:
    with write_transaction(conn):
        _require_open_cart(conn, cart_id)
        product = get_product(conn, product_id)
        existing = cart_repo.get_line_quantity(conn, cart_id, product_id)
        # Merge: the combined quantity is what gets validated.
        _set_line(conn, cart_id, product, quantity + (existing or 0), max_qty)
        result = AddItemResult(_view(conn, cart_id), created=existing is None)
    logger.info("cart_item_added cart_id=%s product_id=%s", cart_id, product_id)
    return result


def update_item(
    conn: sqlite3.Connection, cart_id: str, product_id: str, quantity: int, max_qty: int
) -> Cart:
    with write_transaction(conn):
        _require_open_cart(conn, cart_id)
        if cart_repo.get_line_quantity(conn, cart_id, product_id) is None:
            raise _item_not_found(cart_id, product_id)
        _set_line(conn, cart_id, get_product(conn, product_id), quantity, max_qty)
        return _view(conn, cart_id)


def remove_item(conn: sqlite3.Connection, cart_id: str, product_id: str) -> Cart:
    with write_transaction(conn):
        _require_open_cart(conn, cart_id)
        if not cart_repo.delete_line(conn, cart_id, product_id):
            raise _item_not_found(cart_id, product_id)
        cart_repo.touch_cart(conn, cart_id, utc_now())
        return _view(conn, cart_id)


def require_cart(conn: sqlite3.Connection, cart_id: str) -> CartRecord:
    cart = cart_repo.get_cart(conn, cart_id)
    if cart is None:
        raise DomainError(ErrorCode.CART_NOT_FOUND, "Cart not found.", cart_id=cart_id)
    return cart


def _require_open_cart(conn: sqlite3.Connection, cart_id: str) -> None:
    if require_cart(conn, cart_id).status != CartStatus.OPEN:
        raise DomainError(ErrorCode.CART_NOT_OPEN, "Cart is checked out.", cart_id=cart_id)


def _set_line(
    conn: sqlite3.Connection, cart_id: str, product: Product, quantity: int, max_qty: int
) -> None:
    if not 1 <= quantity <= max_qty:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            f"Line quantity must be between 1 and {max_qty}.",
            product_id=product.id,
            quantity=quantity,
        )
    if quantity > product.stock_quantity:  # soft check, checkout re-checks
        raise DomainError(
            ErrorCode.INSUFFICIENT_STOCK,
            "Not enough stock.",
            items=[
                {
                    "product_id": product.id,
                    "requested": quantity,
                    "available": product.stock_quantity,
                }
            ],
        )
    # The stored price is refreshed on every change, so price_changed means
    # "changed since the customer last touched this line".
    cart_repo.upsert_line(conn, cart_id, product.id, quantity, product.unit_price_cents)
    cart_repo.touch_cart(conn, cart_id, utc_now())


def _item_not_found(cart_id: str, product_id: str) -> DomainError:
    return DomainError(
        ErrorCode.CART_ITEM_NOT_FOUND, "Item not in cart.", cart_id=cart_id, product_id=product_id
    )


def _view(conn: sqlite3.Connection, cart_id: str) -> Cart:
    cart = require_cart(conn, cart_id)
    lines = cart_repo.get_cart_lines(conn, cart_id)
    items = [
        CartItem(
            product_id=line.product_id,
            product_name=line.product_name,
            quantity=line.quantity,
            unit_price_cents=line.unit_price_cents,
            unit_price_at_add_cents=line.unit_price_at_add_cents,
            price_changed=line.unit_price_cents != line.unit_price_at_add_cents,
            line_total_cents=line.line_total_cents,
        )
        for line in lines
    ]
    return Cart(
        id=cart.id,
        status=cart.status,
        items=items,
        subtotal_cents=price([line.line_total_cents for line in lines]).subtotal_cents,
        created_at=cart.created_at,
        updated_at=cart.updated_at,
    )
