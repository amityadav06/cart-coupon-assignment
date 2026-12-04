"""Percentage rounding: exact integer arithmetic, half up (I9)."""

import pytest

from app.domain.money import percent_of_cents


@pytest.mark.parametrize(
    ("amount", "percent", "expected"),
    [
        (999, 10, 100),  # 99.9 -> 100
        (995, 10, 100),  # 99.5 -> 100 (half rounds up)
        (994, 10, 99),  # 99.4 -> 99
        (5, 10, 1),  # 0.5 -> 1 (the exact boundary)
        (4, 10, 0),  # 0.4 -> 0
        (0, 10, 0),
        (1234, 0, 0),
        (1234, 100, 1234),
        (1, 50, 1),  # 0.5 -> 1
        (3, 33, 1),  # 0.99 -> 1
    ],
)
def test_percent_of_cents_rounds_half_up(amount: int, percent: int, expected: int) -> None:
    assert percent_of_cents(amount, percent) == expected


def test_large_amounts_stay_exact() -> None:
    """Integers never lose precision, unlike floats beyond 2**53."""
    amount = 10**18 + 5
    assert percent_of_cents(amount, 10) == (amount * 10 + 50) // 100


@pytest.mark.parametrize(("amount", "percent"), [(-1, 10), (100, -1), (100, 101)])
def test_invalid_inputs_are_rejected(amount: int, percent: int) -> None:
    with pytest.raises(ValueError):
        percent_of_cents(amount, percent)
