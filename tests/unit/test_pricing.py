"""Cart pricing: whole-cart discount, single rounding point, never negative (I7, I9)."""

import pytest

from app.domain.pricing import LineInput, price_lines


def _line(product_id: str, unit_price_cents: int, quantity: int) -> LineInput:
    return LineInput(product_id, f"Product {product_id}", unit_price_cents, quantity)


def test_no_coupon_total_equals_subtotal() -> None:
    result = price_lines([_line("p-1", 7999, 2), _line("p-4", 999, 3)])

    assert [line.line_total_cents for line in result.lines] == [15998, 2997]
    assert result.subtotal_cents == 18995
    assert result.discount_cents == 0
    assert result.total_cents == 18995
    assert result.coupon_percent is None


def test_coupon_discount_rounds_half_up_on_subtotal() -> None:
    result = price_lines([_line("p-4", 999, 1)], coupon_percent=10)

    assert result.discount_cents == 100  # 99.9 -> 100
    assert result.total_cents == 899
    assert result.total_cents == result.subtotal_cents - result.discount_cents


def test_discount_applies_to_whole_cart_not_per_line() -> None:
    """Two 5-cent lines at 10%: per-line rounding would give 1 + 1 = 2 cents off,
    whole-cart rounding gives 10 * 10% = 1 cent. We round once, on the subtotal."""
    result = price_lines([_line("p-6", 5, 1), _line("p-7", 5, 1)], coupon_percent=10)

    assert result.subtotal_cents == 10
    assert result.discount_cents == 1


def test_full_discount_gives_zero_total_never_negative() -> None:
    result = price_lines([_line("p-1", 7999, 1), _line("p-6", 5, 3)], coupon_percent=100)

    assert result.discount_cents == result.subtotal_cents
    assert result.total_cents == 0


def test_tiny_cart_rounding_is_deterministic() -> None:
    results = {price_lines([_line("p-6", 5, 1)], coupon_percent=10) for _ in range(5)}

    assert len(results) == 1
    (result,) = results
    assert (result.subtotal_cents, result.discount_cents, result.total_cents) == (5, 1, 4)


def test_empty_cart_prices_to_zero() -> None:
    result = price_lines([], coupon_percent=10)

    assert (result.subtotal_cents, result.discount_cents, result.total_cents) == (0, 0, 0)


def test_single_item_cart() -> None:
    result = price_lines([_line("p-2", 2499, 1)], coupon_percent=10)

    assert (result.subtotal_cents, result.discount_cents, result.total_cents) == (2499, 250, 2249)


@pytest.mark.parametrize(("unit_price", "quantity"), [(100, 0), (100, -1), (0, 1)])
def test_invalid_lines_are_rejected(unit_price: int, quantity: int) -> None:
    with pytest.raises(ValueError):
        price_lines([_line("p-1", unit_price, quantity)])
