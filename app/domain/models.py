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
class CartLineWithProduct:
    """A cart line joined with the product's *current* name, price and stock."""

    product_id: str
    product_name: str
    quantity: int
    unit_price_at_add_cents: int
    current_unit_price_cents: int
    current_stock_quantity: int
