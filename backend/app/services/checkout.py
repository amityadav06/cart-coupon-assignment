import hashlib
import json
import logging
import sqlite3
from typing import NamedTuple

from app.core.errors import DomainError, ErrorCode
from app.db.database import write_transaction
from app.models.cart import CartLine, CartStatus
from app.models.coupon import CouponStatus
from app.payments import PaymentGateway
from app.pricing import Pricing, price
from app.repositories import cart as cart_repo
from app.repositories import coupon as coupon_repo
from app.repositories import order as order_repo
from app.repositories import product as product_repo
from app.schemas.coupon import Coupon
from app.schemas.order import CheckoutRequest, Order, OrderItem
from app.services.carts import require_cart
from app.utils import new_id, utc_now

logger = logging.getLogger(__name__)


class CheckoutResult(NamedTuple):
    order: Order
    replayed: bool


def get_order(conn: sqlite3.Connection, order_id: str) -> Order:
    order = order_repo.get_order(conn, order_id)
    if order is None:
        raise DomainError(ErrorCode.ORDER_NOT_FOUND, "Order not found.", order_id=order_id)
    return order


def checkout(
    conn: sqlite3.Connection,
    gateway: PaymentGateway,
    cart_id: str,
    idempotency_key: str,
    request: CheckoutRequest,
) -> CheckoutResult:
    try:
        result = _checkout(conn, gateway, cart_id, idempotency_key, request)
    except DomainError as exc:
        logger.info("checkout_rejected cart_id=%s code=%s", cart_id, exc.code)
        raise
    order = result.order
    logger.info(
        "%s order_id=%s order_number=%d total_cents=%d",
        "checkout_replayed" if result.replayed else "order_placed",
        order.id,
        order.order_number,
        order.total_cents,
    )
    if order.coupon_code and not result.replayed:  # log ids only, the code is a bearer secret
        logger.info("coupon_redeemed order_id=%s", order.id)
    return result


def _checkout(
    conn: sqlite3.Connection,
    gateway: PaymentGateway,
    cart_id: str,
    key: str,
    request: CheckoutRequest,
) -> CheckoutResult:
    # The whole checkout is one write transaction. The lock is held from the first
    # statement, so concurrent checkouts run one at a time, and any failure below
    # (shortage, price mismatch, declined payment, a bug) rolls back every write (I5).
    request_hash = _request_hash(cart_id, request)
    with write_transaction(conn):
        record = order_repo.get_idempotency(conn, key)
        if record is not None:  # I3: same key replays, a different request is rejected
            if record.request_hash != request_hash:
                raise DomainError(ErrorCode.IDEMPOTENCY_KEY_REUSED, "Key used for another request.")
            return CheckoutResult(get_order(conn, record.order_id), replayed=True)

        lines = _open_cart_lines(conn, cart_id)
        coupon = _redeemable_coupon(conn, request.coupon_code)
        _take_stock(conn, lines)
        percent = coupon.discount_percent if coupon else None
        pricing = price([line.line_total_cents for line in lines], percent)
        expected = request.expected_total_cents
        if expected is not None and expected != pricing.total_cents:
            raise DomainError(
                ErrorCode.PRICE_CHANGED,
                "Total differs from the expected total.",
                expected_total_cents=expected,
                actual_total_cents=pricing.total_cents,
            )
        order_id = new_id()
        _charge(gateway, order_id, pricing.total_cents, key)
        order = _save_order(conn, order_id, cart_id, lines, pricing, coupon)
        order_repo.insert_idempotency(conn, key, request_hash, order_id, order.created_at)
    return CheckoutResult(order, replayed=False)


def _request_hash(cart_id: str, request: CheckoutRequest) -> str:
    payload = json.dumps({"cart_id": cart_id, **request.model_dump()}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _open_cart_lines(conn: sqlite3.Connection, cart_id: str) -> list[CartLine]:
    if require_cart(conn, cart_id).status != CartStatus.OPEN:
        raise DomainError(ErrorCode.CART_ALREADY_CHECKED_OUT, "Cart already checked out.")
    lines = cart_repo.get_cart_lines(conn, cart_id)
    if not lines:
        raise DomainError(ErrorCode.CART_EMPTY, "Cart is empty.", cart_id=cart_id)
    return lines


def _redeemable_coupon(conn: sqlite3.Connection, code: str | None) -> Coupon | None:
    if code is None:
        return None
    coupon = coupon_repo.get_coupon_by_code(conn, code)
    if coupon is None:
        raise DomainError(ErrorCode.COUPON_NOT_FOUND, "Coupon not found.", coupon_code=code)
    if coupon.status != CouponStatus.AVAILABLE:
        raise DomainError(
            ErrorCode.COUPON_ALREADY_REDEEMED, "Coupon already used.", coupon_code=code
        )
    return coupon


def _take_stock(conn: sqlite3.Connection, lines: list[CartLine]) -> None:
    # Try every line so all shortages are reported at once; lines already
    # decremented are restored by the rollback (no partial orders).
    shortages = [
        {"product_id": ln.product_id, "requested": ln.quantity, "available": ln.stock_quantity}
        for ln in lines
        if not product_repo.decrement_stock(conn, ln.product_id, ln.quantity)
    ]
    if shortages:
        raise DomainError(ErrorCode.INSUFFICIENT_STOCK, "Not enough stock.", items=shortages)


def _charge(gateway: PaymentGateway, order_id: str, amount_cents: int, key: str) -> None:
    if amount_cents == 0:  # e.g. 100% coupon: nothing to collect
        return
    result = gateway.charge(order_id=order_id, amount_cents=amount_cents, idempotency_key=key)
    if not result.succeeded:
        raise DomainError(
            ErrorCode.PAYMENT_FAILED, "Payment declined.", reason=result.failure_reason
        )


def _save_order(
    conn: sqlite3.Connection,
    order_id: str,
    cart_id: str,
    lines: list[CartLine],
    pricing: Pricing,
    coupon: Coupon | None,
) -> Order:
    now = utc_now()
    order = Order(
        id=order_id,
        order_number=order_repo.next_order_number(conn),
        cart_id=cart_id,
        items=[
            OrderItem(  # I8: snapshot of what was charged
                product_id=ln.product_id,
                product_name=ln.product_name,
                unit_price_cents=ln.unit_price_cents,
                quantity=ln.quantity,
                line_total_cents=ln.line_total_cents,
            )
            for ln in lines
        ],
        subtotal_cents=pricing.subtotal_cents,
        discount_cents=pricing.discount_cents,
        total_cents=pricing.total_cents,
        coupon_code=coupon.code if coupon else None,
        coupon_percent_applied=coupon.discount_percent if coupon else None,
        created_at=now,
    )
    # I4: redeem first, so the conditional UPDATE (not a UNIQUE error) decides a race.
    if coupon and not coupon_repo.redeem_coupon(conn, coupon.id, order_id, now):
        raise DomainError(ErrorCode.COUPON_ALREADY_REDEEMED, "Coupon already used.")
    order_repo.insert_order(conn, order, coupon.id if coupon else None)
    if not cart_repo.close_cart(conn, cart_id, now):  # I2 backstop
        raise DomainError(ErrorCode.CART_ALREADY_CHECKED_OUT, "Cart already checked out.")
    return order
