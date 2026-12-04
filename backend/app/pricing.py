from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Pricing:
    subtotal_cents: int
    discount_cents: int
    total_cents: int


def percent_of_cents(amount_cents: int, percent: int) -> int:
    if amount_cents < 0 or not 0 <= percent <= 100:
        raise ValueError(f"invalid amount {amount_cents} or percent {percent}")
    # Integer half-up rounding: adding 50 before floor division turns 0.5 cent into 1 (I9).
    return (amount_cents * percent + 50) // 100


def price(line_totals: Sequence[int], coupon_percent: int | None = None) -> Pricing:
    subtotal = sum(line_totals)
    # Rounded once on the whole subtotal, not per line.
    discount = percent_of_cents(subtotal, coupon_percent) if coupon_percent else 0
    discount = min(discount, subtotal)  # I7: total can never go negative
    return Pricing(subtotal, discount, subtotal - discount)
