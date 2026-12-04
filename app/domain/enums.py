"""Status values stored in the database. Must match the CHECK constraints in schema.sql."""

from enum import StrEnum


class CartStatus(StrEnum):
    """Lifecycle of a cart. A cart becomes CHECKED_OUT once, with its single order (I2)."""

    OPEN = "OPEN"
    CHECKED_OUT = "CHECKED_OUT"


class CouponStatus(StrEnum):
    """Lifecycle of a coupon. AVAILABLE -> REDEEMED happens at most once (I4)."""

    AVAILABLE = "AVAILABLE"
    REDEEMED = "REDEEMED"
