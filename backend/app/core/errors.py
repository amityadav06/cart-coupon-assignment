from enum import StrEnum
from http import HTTPStatus


class ErrorCode(StrEnum):
    PRODUCT_NOT_FOUND = "PRODUCT_NOT_FOUND"
    CART_NOT_FOUND = "CART_NOT_FOUND"
    CART_ITEM_NOT_FOUND = "CART_ITEM_NOT_FOUND"
    ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
    CART_NOT_OPEN = "CART_NOT_OPEN"
    CART_ALREADY_CHECKED_OUT = "CART_ALREADY_CHECKED_OUT"
    INSUFFICIENT_STOCK = "INSUFFICIENT_STOCK"
    COUPON_ALREADY_REDEEMED = "COUPON_ALREADY_REDEEMED"
    NO_ELIGIBLE_MILESTONE = "NO_ELIGIBLE_MILESTONE"
    PRICE_CHANGED = "PRICE_CHANGED"
    CART_EMPTY = "CART_EMPTY"
    COUPON_NOT_FOUND = "COUPON_NOT_FOUND"
    IDEMPOTENCY_KEY_REUSED = "IDEMPOTENCY_KEY_REUSED"
    IDEMPOTENCY_KEY_REQUIRED = "IDEMPOTENCY_KEY_REQUIRED"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    NOT_FOUND = "NOT_FOUND"
    HTTP_ERROR = "HTTP_ERROR"
    SERVICE_BUSY = "SERVICE_BUSY"
    INTERNAL_ERROR = "INTERNAL_ERROR"


# 409 = state conflict (retrying unchanged will not help), 422 = invalid input
_STATUS: dict[ErrorCode, HTTPStatus] = {
    ErrorCode.PRODUCT_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.CART_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.CART_ITEM_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.ORDER_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.CART_NOT_OPEN: HTTPStatus.CONFLICT,
    ErrorCode.CART_ALREADY_CHECKED_OUT: HTTPStatus.CONFLICT,
    ErrorCode.INSUFFICIENT_STOCK: HTTPStatus.CONFLICT,
    ErrorCode.COUPON_ALREADY_REDEEMED: HTTPStatus.CONFLICT,
    ErrorCode.NO_ELIGIBLE_MILESTONE: HTTPStatus.CONFLICT,
    ErrorCode.PRICE_CHANGED: HTTPStatus.CONFLICT,
    ErrorCode.CART_EMPTY: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.COUPON_NOT_FOUND: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.IDEMPOTENCY_KEY_REUSED: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.VALIDATION_ERROR: HTTPStatus.UNPROCESSABLE_ENTITY,
    ErrorCode.IDEMPOTENCY_KEY_REQUIRED: HTTPStatus.BAD_REQUEST,
    ErrorCode.PAYMENT_FAILED: HTTPStatus.PAYMENT_REQUIRED,
}


# Expected business failure; the API turns it into the standard error body.
class DomainError(Exception):
    def __init__(self, code: ErrorCode, message: str, **details: object) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    @property
    def status(self) -> HTTPStatus:
        return _STATUS[self.code]
