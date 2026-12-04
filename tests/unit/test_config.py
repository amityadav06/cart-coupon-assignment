"""Settings validation: bad configuration must fail fast at startup."""

import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize("n", [0, -1])
def test_coupon_every_n_orders_must_be_at_least_one(n: int) -> None:
    with pytest.raises(ValidationError, match="coupon_every_n_orders"):
        Settings(coupon_every_n_orders=n)


@pytest.mark.parametrize("percent", [0, 101])
def test_coupon_discount_percent_must_be_1_to_100(percent: int) -> None:
    with pytest.raises(ValidationError, match="coupon_discount_percent"):
        Settings(coupon_discount_percent=percent)


def test_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COUPON_EVERY_N_ORDERS", "7")
    monkeypatch.setenv("COUPON_DISCOUNT_PERCENT", "25")
    settings = Settings()
    assert settings.coupon_every_n_orders == 7
    assert settings.coupon_discount_percent == 25
