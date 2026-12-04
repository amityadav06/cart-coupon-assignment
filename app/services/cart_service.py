"""Cart rules: create, view, add/merge, update and remove lines.

Every mutation runs inside `write_transaction` and re-checks that the cart is OPEN
*inside* that transaction. Because the write lock is held from the first statement,
a cart edit and a checkout of the same cart are serialised: an edit can never slip into
a cart after checkout has closed it, and checkout always sees a complete edit.

Carts never reserve stock. The stock check here is a soft, early warning for the
customer; the authoritative check happens at checkout (see DECISIONS.md).
"""

import logging
import sqlite3
from dataclasses import dataclass

from app.db.transaction import read_transaction, write_transaction
from app.domain.clock import new_id, utc_now_iso
from app.domain.enums import CartStatus
from app.domain.models import Cart, CartLine, Product
from app.domain.pricing import LineInput, price_lines
from app.errors import (
    CartItemNotFound,
    CartNotFound,
    CartNotOpen,
    InsufficientStock,
    ProductNotFound,
    QuantityOutOfRange,
    StockShortage,
)
from app.repositories import cart_repo, product_repo

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CartItemView:
    """A cart line priced at the product's *current* price."""

    product_id: str
    product_name: str
    quantity: int
    unit_price_cents: int
    unit_price_at_add_cents: int
    price_changed: bool
    line_total_cents: int


@dataclass(frozen=True)
class CartView:
    """A cart as the customer sees it now. The subtotal is indicative; checkout re-prices."""

    id: str
    status: CartStatus
    items: tuple[CartItemView, ...]
    subtotal_cents: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class AddItemResult:
    """Outcome of adding a product: the updated cart and whether a new line was created."""

    cart: CartView
    line_created: bool


def create_cart(conn: sqlite3.Connection) -> CartView:
    """Create an empty OPEN cart."""
    now = utc_now_iso()
    cart = Cart(id=new_id(), status=CartStatus.OPEN, created_at=now, updated_at=now)
    with write_transaction(conn):
        cart_repo.insert_cart(conn, cart)
    logger.info("cart_created cart_id=%s", cart.id)
    return CartView(cart.id, cart.status, (), 0, cart.created_at, cart.updated_at)


def get_cart(conn: sqlite3.Connection, cart_id: str) -> CartView:
    """The cart with current prices and `price_changed` flags.

    A read transaction keeps the header and lines from one consistent snapshot.
    """
    with read_transaction(conn):
        return _build_view(conn, _load_cart(conn, cart_id))


def add_item(
    conn: sqlite3.Connection,
    cart_id: str,
    product_id: str,
    quantity: int,
    max_qty_per_line: int,
) -> AddItemResult:
    """Add a product, merging into an existing line (quantities add up).

    The combined quantity is what gets validated, so merging can never exceed the line
    limit or the current stock.
    """
    _require_quantity_in_range(product_id, quantity, max_qty_per_line)
    with write_transaction(conn):
        cart = _load_open_cart(conn, cart_id)
        product = _load_product(conn, product_id)
        existing = cart_repo.get_line(conn, cart_id, product_id)
        new_quantity = quantity + (existing.quantity if existing else 0)
        _require_quantity_in_range(product_id, new_quantity, max_qty_per_line)
        _require_stock_available(product, new_quantity)

        # The recorded price is refreshed on every explicit change to the line: the
        # customer has just acted on the current price, so it no longer counts as changed.
        line = CartLine(cart_id, product_id, new_quantity, product.unit_price_cents)
        if existing is None:
            cart_repo.insert_line(conn, line)
        else:
            cart_repo.update_line(conn, line)
        view = _touch_and_view(conn, cart)
    logger.info(
        "cart_item_added cart_id=%s product_id=%s quantity=%d merged=%s",
        cart_id,
        product_id,
        new_quantity,
        existing is not None,
    )
    return AddItemResult(cart=view, line_created=existing is None)


def update_item(
    conn: sqlite3.Connection,
    cart_id: str,
    product_id: str,
    quantity: int,
    max_qty_per_line: int,
) -> CartView:
    """Set a line's quantity (replaces, does not add). Use remove_item to delete a line."""
    _require_quantity_in_range(product_id, quantity, max_qty_per_line)
    with write_transaction(conn):
        cart = _load_open_cart(conn, cart_id)
        if cart_repo.get_line(conn, cart_id, product_id) is None:
            raise CartItemNotFound(cart_id, product_id)
        product = _load_product(conn, product_id)
        _require_stock_available(product, quantity)
        cart_repo.update_line(
            conn, CartLine(cart_id, product_id, quantity, product.unit_price_cents)
        )
        view = _touch_and_view(conn, cart)
    logger.info(
        "cart_item_updated cart_id=%s product_id=%s quantity=%d", cart_id, product_id, quantity
    )
    return view


def remove_item(conn: sqlite3.Connection, cart_id: str, product_id: str) -> CartView:
    """Remove a product line from an open cart."""
    with write_transaction(conn):
        cart = _load_open_cart(conn, cart_id)
        if not cart_repo.delete_line(conn, cart_id, product_id):
            raise CartItemNotFound(cart_id, product_id)
        view = _touch_and_view(conn, cart)
    logger.info("cart_item_removed cart_id=%s product_id=%s", cart_id, product_id)
    return view


def _load_cart(conn: sqlite3.Connection, cart_id: str) -> Cart:
    cart = cart_repo.get_cart(conn, cart_id)
    if cart is None:
        raise CartNotFound(cart_id)
    return cart


def _load_open_cart(conn: sqlite3.Connection, cart_id: str) -> Cart:
    """Load the cart and insist it is OPEN. Called inside the write transaction, so the
    status cannot change between this check and our write."""
    cart = _load_cart(conn, cart_id)
    if cart.status != CartStatus.OPEN:
        raise CartNotOpen(cart_id)
    return cart


def _load_product(conn: sqlite3.Connection, product_id: str) -> Product:
    product = product_repo.get_product(conn, product_id)
    if product is None:
        raise ProductNotFound(product_id)
    return product


def _require_quantity_in_range(product_id: str, quantity: int, max_qty_per_line: int) -> None:
    if not 1 <= quantity <= max_qty_per_line:
        raise QuantityOutOfRange(product_id, quantity, max_qty_per_line)


def _require_stock_available(product: Product, quantity: int) -> None:
    """Soft check only: nothing is reserved, so stock may still run out before checkout."""
    if quantity > product.stock_quantity:
        raise InsufficientStock(
            [StockShortage(product.id, requested=quantity, available=product.stock_quantity)]
        )


def _touch_and_view(conn: sqlite3.Connection, cart: Cart) -> CartView:
    now = utc_now_iso()
    cart_repo.touch_cart(conn, cart.id, now)
    return _build_view(conn, Cart(cart.id, cart.status, cart.created_at, now))


def _build_view(conn: sqlite3.Connection, cart: Cart) -> CartView:
    lines = cart_repo.list_lines_with_products(conn, cart.id)
    # Priced through the same pure function checkout uses, so the numbers always agree.
    pricing = price_lines(
        [
            LineInput(
                line.product_id, line.product_name, line.current_unit_price_cents, line.quantity
            )
            for line in lines
        ]
    )
    items = tuple(
        CartItemView(
            product_id=line.product_id,
            product_name=line.product_name,
            quantity=line.quantity,
            unit_price_cents=line.current_unit_price_cents,
            unit_price_at_add_cents=line.unit_price_at_add_cents,
            price_changed=line.current_unit_price_cents != line.unit_price_at_add_cents,
            line_total_cents=priced.line_total_cents,
        )
        for line, priced in zip(lines, pricing.lines, strict=True)
    )
    return CartView(
        id=cart.id,
        status=cart.status,
        items=items,
        subtotal_cents=pricing.subtotal_cents,
        created_at=cart.created_at,
        updated_at=cart.updated_at,
    )
