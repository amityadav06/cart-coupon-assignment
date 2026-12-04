from dataclasses import dataclass
from enum import StrEnum


class CartStatus(StrEnum):
    OPEN = "OPEN"
    CHECKED_OUT = "CHECKED_OUT"


@dataclass(frozen=True)
class CartRecord:
    id: str
    status: CartStatus
    created_at: str
    updated_at: str


# A cart line joined with the product's current name, price and stock.
@dataclass(frozen=True)
class CartLine:
    product_id: str
    product_name: str
    quantity: int
    unit_price_at_add_cents: int
    unit_price_cents: int
    stock_quantity: int

    @property
    def line_total_cents(self) -> int:
        return self.unit_price_cents * self.quantity
