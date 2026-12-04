import logging
import secrets
import sqlite3

from app import crud
from app.core.config import Settings
from app.core.db import read_transaction, write_transaction
from app.core.errors import DomainError, ErrorCode
from app.models import CouponStatus, new_id, utc_now
from app.schemas import Coupon, CouponProgress, Report

logger = logging.getLogger(__name__)


# Milestone k is reached once successful orders >= k * N. Each call creates the coupon
# for the lowest reached milestone that has none yet.
def generate_coupon(conn: sqlite3.Connection, settings: Settings) -> Coupon:
    with write_transaction(conn):  # serialises concurrent generate calls
        orders = crud.count_orders(conn)
        milestone = _claimable_milestone(conn, orders, settings.coupon_every_n_orders)
        if milestone is None:
            raise DomainError(
                ErrorCode.NO_ELIGIBLE_MILESTONE,
                "No milestone is waiting for a coupon.",
                successful_orders=orders,
                every_n_orders=settings.coupon_every_n_orders,
            )
        coupon = Coupon(
            id=new_id(),
            code=secrets.token_urlsafe(8),
            milestone=milestone,
            discount_percent=settings.coupon_discount_percent,  # copied at generation
            status=CouponStatus.AVAILABLE,
            created_at=utc_now(),
            redeemed_at=None,
            redeemed_order_id=None,
        )
        crud.insert_coupon(conn, coupon)  # I6: milestone UNIQUE is the backstop
    logger.info("coupon_generated coupon_id=%s milestone=%d", coupon.id, milestone)
    return coupon


def coupon_progress(conn: sqlite3.Connection, settings: Settings) -> CouponProgress:
    every_n = settings.coupon_every_n_orders
    with read_transaction(conn):
        orders = crud.count_orders(conn)
        milestone = _claimable_milestone(conn, orders, every_n)
    return CouponProgress(
        successful_orders=orders,
        every_n_orders=every_n,
        discount_percent=settings.coupon_discount_percent,
        claimable_milestone=milestone,
        orders_until_next_milestone=every_n - orders % every_n,
    )


def _claimable_milestone(conn: sqlite3.Connection, orders: int, every_n: int) -> int | None:
    taken = crud.coupon_milestones(conn)
    return next((m for m in range(1, orders // every_n + 1) if m not in taken), None)


def list_coupons(conn: sqlite3.Connection) -> list[Coupon]:
    return crud.list_coupons(conn)


def sales_report(conn: sqlite3.Connection) -> Report:
    with read_transaction(conn):  # one snapshot, so the figures reconcile (I10)
        return crud.sales_report(conn)
