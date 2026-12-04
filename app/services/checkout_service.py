"""Checkout: turn an OPEN cart into exactly one order, safely under retries and races.

Everything happens inside ONE `write_transaction` (BEGIN IMMEDIATE):

  1. idempotency lookup  -> replay the stored order, or 422 if the key was reused
  2. load cart           -> 404 / 409 already checked out / 422 empty
  3. (coupon validation  -> added in phase 5)
  4. lines are loaded sorted by product id (consistent lock order)
  5. conditional stock decrement per line; collect every shortage, then fail once
  6. price at *current* prices; optional expected_total_cents guard
  7. charge the payment gateway
  8. insert order + item snapshots, close the cart, store the idempotency key
  9. COMMIT

Why one transaction: any failure at any step (a shortage, a price mismatch, a declined
payment, even a bug) raises, and `write_transaction` rolls back every write made so
far. That is what makes a failed checkout side-effect free (I5).

Why BEGIN IMMEDIATE: the write lock is taken before step 1, so two checkouts never
interleave. Two retries with the same key run one after the other and the second
finds the first's idempotency row (I3); two different keys for one cart run one after
the other and the second finds the cart CHECKED_OUT (I2). The conditional UPDATEs and
UNIQUE constraints still guard each invariant on their own, so correctness does not
rest on the lock alone.
"""

import hashlib
import json
import logging
import sqlite3
from dataclasses import dataclass

from app.db.transaction import write_transaction
from app.domain.clock import new_id, utc_now_iso
from app.domain.enums import CartStatus
from app.domain.models import CartLineWithProduct, IdempotencyRecord, Order, OrderItem
from app.domain.pricing import LineInput, PriceBreakdown, price_lines
from app.errors import (
    CartAlreadyCheckedOut,
    CartEmpty,
    CartNotFound,
    DomainError,
    IdempotencyKeyReused,
    InsufficientStock,
    PaymentFailed,
    PriceChanged,
    StockShortage,
)
from app.payments.gateway import PaymentGateway
from app.repositories import cart_repo, idempotency_repo, order_repo, product_repo

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CheckoutCommand:
    """Everything that defines one checkout request."""

    cart_id: str
    idempotency_key: str
    expected_total_cents: int | None = None


@dataclass(frozen=True)
class CheckoutResult:
    """The order, and whether it was replayed from an earlier identical request."""

    order: Order
    replayed: bool


def checkout(
    conn: sqlite3.Connection, gateway: PaymentGateway, command: CheckoutCommand
) -> CheckoutResult:
    """Place the order for a cart, or replay it if this exact request already succeeded."""
    try:
        result = _checkout_atomically(conn, gateway, command)
    except DomainError as exc:
        logger.info("checkout_rejected cart_id=%s code=%s", command.cart_id, exc.code)
        raise
    order = result.order
    event = "checkout_replayed" if result.replayed else "order_placed"
    logger.info(
        "%s order_id=%s order_number=%d cart_id=%s total_cents=%d",
        event,
        order.id,
        order.order_number,
        order.cart_id,
        order.total_cents,
    )
    return result


def request_hash(command: CheckoutCommand) -> str:
    """Fingerprint of what the client asked for, so a reused key can be detected.

    The cart id is included: the same key sent for a different cart is a different
    request (422), not a replay.
    """
    payload = {"cart_id": command.cart_id, "expected_total_cents": command.expected_total_cents}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _checkout_atomically(
    conn: sqlite3.Connection, gateway: PaymentGateway, command: CheckoutCommand
) -> CheckoutResult:
    fingerprint = request_hash(command)
    with write_transaction(conn):
        replay = _find_replay(conn, command.idempotency_key, fingerprint)
        if replay is not None:
            return CheckoutResult(order=replay, replayed=True)
        lines = _load_checkout_lines(conn, command.cart_id)
        _take_stock(conn, lines)
        pricing = price_lines(
            [
                LineInput(ln.product_id, ln.product_name, ln.current_unit_price_cents, ln.quantity)
                for ln in lines
            ]
        )
        _require_expected_total(command.expected_total_cents, pricing.total_cents)
        order_id = new_id()
        _charge(gateway, order_id, pricing.total_cents, command.idempotency_key)
        order = _record_order(conn, command, order_id, pricing, fingerprint)
    return CheckoutResult(order=order, replayed=False)


def _find_replay(conn: sqlite3.Connection, key: str, fingerprint: str) -> Order | None:
    """Step 1 (I3). Only successful checkouts are stored, so a key whose earlier attempt
    failed is simply not found here and the checkout runs again."""
    record = idempotency_repo.get_record(conn, key)
    if record is None:
        return None
    if record.request_hash != fingerprint:
        raise IdempotencyKeyReused()
    order = order_repo.get_order(conn, record.order_id)
    if order is None:  # FK makes this impossible; fail loudly rather than mis-replay.
        raise RuntimeError(f"idempotency key {key} points at missing order {record.order_id}")
    return order


def _load_checkout_lines(conn: sqlite3.Connection, cart_id: str) -> list[CartLineWithProduct]:
    """Step 2. Lines come back sorted by product id (step 4's consistent lock order)."""
    cart = cart_repo.get_cart(conn, cart_id)
    if cart is None:
        raise CartNotFound(cart_id)
    if cart.status != CartStatus.OPEN:
        raise CartAlreadyCheckedOut(cart_id)
    lines = cart_repo.list_lines_with_products(conn, cart_id)
    if not lines:
        raise CartEmpty(cart_id)
    return lines


def _take_stock(conn: sqlite3.Connection, lines: list[CartLineWithProduct]) -> None:
    """Step 5 (I1). Decrement every line, collecting all shortages before failing.

    Lines that did decrement before a shortage is found are undone by the rollback
    when InsufficientStock propagates, so no partial order ever exists (I5).
    `current_stock_quantity` was read under the same write lock, so it is exact.
    """
    shortages = [
        StockShortage(line.product_id, line.quantity, line.current_stock_quantity)
        for line in lines
        if not product_repo.decrement_stock(conn, line.product_id, line.quantity)
    ]
    if shortages:
        raise InsufficientStock(shortages)


def _require_expected_total(expected_total_cents: int | None, actual_total_cents: int) -> None:
    """Step 6 guard: lets a client refuse to pay a total it has not seen."""
    if expected_total_cents is not None and expected_total_cents != actual_total_cents:
        raise PriceChanged(expected_total_cents, actual_total_cents)


def _charge(gateway: PaymentGateway, order_id: str, amount_cents: int, key: str) -> None:
    """Step 7. A decline raises, rolling back the stock taken in step 5 (I5).

    A zero total (possible with a 100% coupon) has nothing to collect, so no charge
    is attempted; real providers reject zero-amount charges.
    """
    if amount_cents == 0:
        return
    result = gateway.charge(order_id=order_id, amount_cents=amount_cents, idempotency_key=key)
    if not result.succeeded:
        raise PaymentFailed(result.failure_reason or "declined")
    logger.info("payment_captured order_id=%s reference=%s", order_id, result.reference)


def _record_order(
    conn: sqlite3.Connection,
    command: CheckoutCommand,
    order_id: str,
    pricing: PriceBreakdown,
    fingerprint: str,
) -> Order:
    """Step 8: persist the order snapshot (I8), close the cart (I2), store the key (I3)."""
    now = utc_now_iso()
    order_repo.insert_order(conn, _new_order(conn, order_id, command.cart_id, pricing, now))
    # I2 backstop: conditional on status OPEN; orders.cart_id UNIQUE would also refuse.
    if not cart_repo.mark_checked_out(conn, command.cart_id, now):
        raise CartAlreadyCheckedOut(command.cart_id)
    idempotency_repo.insert_record(
        conn, IdempotencyRecord(command.idempotency_key, fingerprint, order_id, now)
    )
    # Re-read so a first response and any later replay are built by the same code
    # from the same rows, and are therefore identical.
    order = order_repo.get_order(conn, order_id)
    if order is None:
        raise RuntimeError(f"order {order_id} missing right after insert")
    return order


def _new_order(
    conn: sqlite3.Connection, order_id: str, cart_id: str, pricing: PriceBreakdown, now: str
) -> Order:
    return Order(
        id=order_id,
        order_number=order_repo.next_order_number(conn),
        cart_id=cart_id,
        items=tuple(
            OrderItem(
                product_id=line.product_id,
                product_name=line.product_name,
                unit_price_cents=line.unit_price_cents,
                quantity=line.quantity,
                line_total_cents=line.line_total_cents,
            )
            for line in pricing.lines
        ),
        subtotal_cents=pricing.subtotal_cents,
        discount_cents=pricing.discount_cents,
        total_cents=pricing.total_cents,
        coupon_id=None,
        coupon_code=None,
        coupon_percent_applied=None,
        created_at=now,
    )
