"""Pure pricing: cart lines + optional coupon percent -> subtotal, discount, total.

This is the only place a discount is computed or rounded. No I/O, so it is trivially
testable and the checkout service and cart view can never disagree on a total.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.money import percent_of_cents


@dataclass(frozen=True)
class LineInput:
    """A product and quantity to price, at the price being charged now."""

    product_id: str
    product_name: str
    unit_price_cents: int
    quantity: int


@dataclass(frozen=True)
class PricedLine:
    """A priced line; this is what an order item snapshots (I8)."""

    product_id: str
    product_name: str
    unit_price_cents: int
    quantity: int
    line_total_cents: int


@dataclass(frozen=True)
class PriceBreakdown:
    """Totals for a whole cart. Always satisfies total = subtotal - discount >= 0 (I7)."""

    lines: tuple[PricedLine, ...]
    subtotal_cents: int
    discount_cents: int
    total_cents: int
    coupon_percent: int | None


def price_lines(lines: Sequence[LineInput], coupon_percent: int | None = None) -> PriceBreakdown:
    """Price a cart, applying an optional percentage coupon to the whole subtotal.

    The discount is rounded once, on the subtotal, rather than per line: per-line
    rounding can drift by a cent per line and makes totals depend on line grouping.
    """
    priced = tuple(_price_line(line) for line in lines)
    subtotal = sum(line.line_total_cents for line in priced)
    discount = 0 if coupon_percent is None else percent_of_cents(subtotal, coupon_percent)
    # I7: never discount more than the subtotal, so the total can never go negative.
    # (Unreachable while percent <= 100, but it keeps the guarantee local and explicit.)
    discount = min(discount, subtotal)
    return PriceBreakdown(
        lines=priced,
        subtotal_cents=subtotal,
        discount_cents=discount,
        total_cents=subtotal - discount,
        coupon_percent=coupon_percent,
    )


def _price_line(line: LineInput) -> PricedLine:
    if line.quantity <= 0:
        raise ValueError(f"quantity must be > 0 for {line.product_id}, got {line.quantity}")
    if line.unit_price_cents <= 0:
        raise ValueError(f"unit price must be > 0 for {line.product_id}")
    return PricedLine(
        product_id=line.product_id,
        product_name=line.product_name,
        unit_price_cents=line.unit_price_cents,
        quantity=line.quantity,
        line_total_cents=line.unit_price_cents * line.quantity,
    )
