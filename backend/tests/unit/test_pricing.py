import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.pricing import percent_of_cents, price


@pytest.mark.parametrize(
    ("amount", "percent", "expected"),
    [
        (999, 10, 100),  # 99.9 -> 100
        (995, 10, 100),  # 99.5 -> 100, half rounds up
        (994, 10, 99),  # 99.4 -> 99
        (5, 10, 1),  # 0.5 -> 1
        (4, 10, 0),
        (0, 10, 0),
        (1234, 100, 1234),
        (10**18 + 5, 10, (10**19 + 50 + 50) // 100),  # exact beyond float precision
    ],
)
def test_percent_rounds_half_up(amount: int, percent: int, expected: int) -> None:
    assert percent_of_cents(amount, percent) == expected


@pytest.mark.parametrize(("amount", "percent"), [(-1, 10), (100, -1), (100, 101)])
def test_percent_rejects_invalid_input(amount: int, percent: int) -> None:
    with pytest.raises(ValueError):
        percent_of_cents(amount, percent)


def test_no_coupon() -> None:
    assert price([15998, 2997]) == price([15998, 2997], None)
    result = price([15998, 2997])
    assert (result.subtotal_cents, result.discount_cents, result.total_cents) == (18995, 0, 18995)


def test_discount_rounded_once_on_whole_cart() -> None:
    # Per-line rounding would give 1 + 1 = 2 cents off; whole-cart gives 1.
    result = price([5, 5], coupon_percent=10)
    assert (result.subtotal_cents, result.discount_cents, result.total_cents) == (10, 1, 9)


def test_full_discount_never_negative() -> None:
    result = price([7999, 15], coupon_percent=100)
    assert result.total_cents == 0
    assert result.discount_cents == result.subtotal_cents


def test_empty_and_single_item() -> None:
    assert price([], 10).total_cents == 0
    assert price([2499], 10).discount_cents == 250


@pytest.mark.parametrize("bad", [{"coupon_every_n_orders": 0}, {"coupon_discount_percent": 101}])
def test_invalid_settings_fail_fast(bad: dict[str, int]) -> None:
    with pytest.raises(ValidationError):
        Settings(**bad)  # type: ignore[arg-type]
