"""Domain errors and the stable error codes clients branch on.

Business logic raises these; it never returns error codes or None for failure.
One handler (app/api/error_handlers.py) turns them into the standard JSON error body.
"""

from dataclasses import asdict, dataclass
from enum import StrEnum
from http import HTTPStatus
from typing import ClassVar


class ErrorCode(StrEnum):
    """Every machine-readable error code the API can return."""

    # Domain errors
    PRODUCT_NOT_FOUND = "PRODUCT_NOT_FOUND"
    CART_NOT_FOUND = "CART_NOT_FOUND"
    CART_ITEM_NOT_FOUND = "CART_ITEM_NOT_FOUND"
    CART_NOT_OPEN = "CART_NOT_OPEN"
    CART_EMPTY = "CART_EMPTY"
    CART_ALREADY_CHECKED_OUT = "CART_ALREADY_CHECKED_OUT"
    INSUFFICIENT_STOCK = "INSUFFICIENT_STOCK"
    COUPON_NOT_FOUND = "COUPON_NOT_FOUND"
    COUPON_ALREADY_REDEEMED = "COUPON_ALREADY_REDEEMED"
    NO_ELIGIBLE_MILESTONE = "NO_ELIGIBLE_MILESTONE"
    PRICE_CHANGED = "PRICE_CHANGED"
    IDEMPOTENCY_KEY_REQUIRED = "IDEMPOTENCY_KEY_REQUIRED"
    IDEMPOTENCY_KEY_REUSED = "IDEMPOTENCY_KEY_REUSED"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
    # Transport / infrastructure errors
    VALIDATION_ERROR = "VALIDATION_ERROR"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    HTTP_ERROR = "HTTP_ERROR"
    SERVICE_BUSY = "SERVICE_BUSY"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class DomainError(Exception):
    """Base for expected business failures. Subclasses fix `code` and `status`."""

    code: ClassVar[ErrorCode]
    status: ClassVar[HTTPStatus]

    def __init__(self, message: str, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, object] = details or {}


# --- 400 / 402 -------------------------------------------------------------------


class IdempotencyKeyRequired(DomainError):
    code = ErrorCode.IDEMPOTENCY_KEY_REQUIRED
    status = HTTPStatus.BAD_REQUEST

    def __init__(self) -> None:
        super().__init__("The Idempotency-Key header is required for checkout.")


class PaymentFailed(DomainError):
    code = ErrorCode.PAYMENT_FAILED
    status = HTTPStatus.PAYMENT_REQUIRED

    def __init__(self, reason: str) -> None:
        super().__init__("Payment was declined.", {"reason": reason})


# --- 404 -------------------------------------------------------------------------


class ProductNotFound(DomainError):
    code = ErrorCode.PRODUCT_NOT_FOUND
    status = HTTPStatus.NOT_FOUND

    def __init__(self, product_id: str) -> None:
        super().__init__(f"Product {product_id} does not exist.", {"product_id": product_id})


class CartNotFound(DomainError):
    code = ErrorCode.CART_NOT_FOUND
    status = HTTPStatus.NOT_FOUND

    def __init__(self, cart_id: str) -> None:
        super().__init__(f"Cart {cart_id} does not exist.", {"cart_id": cart_id})


class CartItemNotFound(DomainError):
    code = ErrorCode.CART_ITEM_NOT_FOUND
    status = HTTPStatus.NOT_FOUND

    def __init__(self, cart_id: str, product_id: str) -> None:
        super().__init__(
            f"Product {product_id} is not in cart {cart_id}.",
            {"cart_id": cart_id, "product_id": product_id},
        )


class OrderNotFound(DomainError):
    code = ErrorCode.ORDER_NOT_FOUND
    status = HTTPStatus.NOT_FOUND

    def __init__(self, order_id: str) -> None:
        super().__init__(f"Order {order_id} does not exist.", {"order_id": order_id})


# --- 409: state conflicts (retrying unchanged will not help) ---------------------


class CartNotOpen(DomainError):
    code = ErrorCode.CART_NOT_OPEN
    status = HTTPStatus.CONFLICT

    def __init__(self, cart_id: str) -> None:
        super().__init__(
            f"Cart {cart_id} is checked out and can no longer be changed.", {"cart_id": cart_id}
        )


class CartAlreadyCheckedOut(DomainError):
    code = ErrorCode.CART_ALREADY_CHECKED_OUT
    status = HTTPStatus.CONFLICT

    def __init__(self, cart_id: str) -> None:
        super().__init__(f"Cart {cart_id} has already been checked out.", {"cart_id": cart_id})


@dataclass(frozen=True)
class StockShortage:
    """One product that cannot be supplied in the requested quantity."""

    product_id: str
    requested: int
    available: int


class InsufficientStock(DomainError):
    code = ErrorCode.INSUFFICIENT_STOCK
    status = HTTPStatus.CONFLICT

    def __init__(self, shortages: list[StockShortage]) -> None:
        # All failing lines are reported at once so the client can fix the cart in one go.
        super().__init__(
            "Not enough stock for one or more products.",
            {"items": [asdict(shortage) for shortage in shortages]},
        )
        self.shortages = shortages


class CouponAlreadyRedeemed(DomainError):
    code = ErrorCode.COUPON_ALREADY_REDEEMED
    status = HTTPStatus.CONFLICT

    def __init__(self, coupon_code: str) -> None:
        super().__init__("This coupon has already been redeemed.", {"coupon_code": coupon_code})


class NoEligibleMilestone(DomainError):
    code = ErrorCode.NO_ELIGIBLE_MILESTONE
    status = HTTPStatus.CONFLICT

    def __init__(self, successful_orders: int, every_n_orders: int) -> None:
        super().__init__(
            "No order milestone is waiting for a coupon.",
            {"successful_orders": successful_orders, "every_n_orders": every_n_orders},
        )


class PriceChanged(DomainError):
    code = ErrorCode.PRICE_CHANGED
    status = HTTPStatus.CONFLICT

    def __init__(self, expected_total_cents: int, actual_total_cents: int) -> None:
        super().__init__(
            "The order total differs from the expected total.",
            {
                "expected_total_cents": expected_total_cents,
                "actual_total_cents": actual_total_cents,
            },
        )


# --- 422: invalid input ------------------------------------------------------------


class CartEmpty(DomainError):
    code = ErrorCode.CART_EMPTY
    status = HTTPStatus.UNPROCESSABLE_ENTITY

    def __init__(self, cart_id: str) -> None:
        super().__init__(f"Cart {cart_id} has no items.", {"cart_id": cart_id})


class QuantityOutOfRange(DomainError):
    """The line quantity is outside 1..MAX_QTY_PER_LINE.

    Uses VALIDATION_ERROR because the limit is runtime configuration, so it is checked in
    the service rather than in the request schema; to clients it is the same kind of error.
    """

    code = ErrorCode.VALIDATION_ERROR
    status = HTTPStatus.UNPROCESSABLE_ENTITY

    def __init__(self, product_id: str, quantity: int, max_qty_per_line: int) -> None:
        super().__init__(
            f"Line quantity must be between 1 and {max_qty_per_line}.",
            {"product_id": product_id, "quantity": quantity, "max_qty_per_line": max_qty_per_line},
        )


class CouponNotFound(DomainError):
    code = ErrorCode.COUPON_NOT_FOUND
    status = HTTPStatus.UNPROCESSABLE_ENTITY

    def __init__(self, coupon_code: str) -> None:
        super().__init__("This coupon code does not exist.", {"coupon_code": coupon_code})


class IdempotencyKeyReused(DomainError):
    code = ErrorCode.IDEMPOTENCY_KEY_REUSED
    status = HTTPStatus.UNPROCESSABLE_ENTITY

    def __init__(self) -> None:
        super().__init__("This Idempotency-Key was already used for a different request.")
