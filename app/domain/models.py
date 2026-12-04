"""Records passed between repositories and services. Immutable by design."""

from dataclasses import dataclass

from app.domain.enums import CartStatus


@dataclass(frozen=True)
class Product:
    """A catalogue product with its current price and stock."""

    id: str
    name: str
    unit_price_cents: int
    stock_quantity: int


@dataclass(frozen=True)
class Cart:
    """A cart header (its lines are loaded separately)."""

    id: str
    status: CartStatus
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class CartLine:
    """One product line in a cart, as stored."""

    cart_id: str
    product_id: str
    quantity: int
    unit_price_at_add_cents: int


@dataclass(frozen=True)
class OrderItem:
    """Snapshot of one charged line (I8): later product changes never alter it."""

    product_id: str
    product_name: str
    unit_price_cents: int
    quantity: int
    line_total_cents: int


@dataclass(frozen=True)
class Order:
    """A successfully placed order with everything needed to explain its total."""

    id: str
    order_number: int
    cart_id: str
    items: tuple[OrderItem, ...]
    subtotal_cents: int
    discount_cents: int
    total_cents: int
    coupon_id: str | None
    coupon_code: str | None
    coupon_percent_applied: int | None
    created_at: str


@dataclass(frozen=True)
class IdempotencyRecord:
    """A completed checkout, keyed by the client's Idempotency-Key (I3)."""

    key: str
    request_hash: str
    order_id: str
    created_at: str


@dataclass(frozen=True)
class CartLineWithProduct:
    """A cart line joined with the product's *current* name, price and stock."""

    product_id: str
    product_name: str
    quantity: int
    unit_price_at_add_cents: int
    current_unit_price_cents: int
    current_stock_quantity: int
