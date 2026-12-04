"""Money helpers. All amounts are integer cents; floats never touch money (I9)."""

PERCENT_DENOMINATOR = 100
# Adding half the denominator before floor division rounds half up: 0.5 cent -> 1 cent.
HALF_UP_OFFSET = PERCENT_DENOMINATOR // 2


def percent_of_cents(amount_cents: int, percent: int) -> int:
    """Return `percent`% of `amount_cents`, rounded half up, in exact integer arithmetic.

    Example: 10% of 999 cents = 99.9 -> 100; 10% of 5 cents = 0.5 -> 1; 10% of 4 -> 0.
    """
    if amount_cents < 0:
        raise ValueError(f"amount_cents must be >= 0, got {amount_cents}")
    if not 0 <= percent <= PERCENT_DENOMINATOR:
        raise ValueError(f"percent must be between 0 and 100, got {percent}")
    return (amount_cents * percent + HALF_UP_OFFSET) // PERCENT_DENOMINATOR
