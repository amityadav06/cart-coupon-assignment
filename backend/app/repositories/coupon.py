import sqlite3

from app.models.coupon import CouponStatus
from app.schemas.coupon import Coupon

_COUPON_COLUMNS = (
    "id, code, milestone, discount_percent, status, created_at, redeemed_at, redeemed_order_id"
)


def get_coupon_by_code(conn: sqlite3.Connection, code: str) -> Coupon | None:
    row = conn.execute(f"SELECT {_COUPON_COLUMNS} FROM coupons WHERE code = ?", (code,)).fetchone()
    return Coupon.model_validate(dict(row)) if row else None


def list_coupons(conn: sqlite3.Connection) -> list[Coupon]:
    rows = conn.execute(f"SELECT {_COUPON_COLUMNS} FROM coupons ORDER BY milestone").fetchall()
    return [Coupon.model_validate(dict(row)) for row in rows]


def coupon_milestones(conn: sqlite3.Connection) -> set[int]:
    return {int(row[0]) for row in conn.execute("SELECT milestone FROM coupons")}


def insert_coupon(conn: sqlite3.Connection, coupon: Coupon) -> None:
    conn.execute(
        f"INSERT INTO coupons ({_COUPON_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            coupon.id,
            coupon.code,
            coupon.milestone,
            coupon.discount_percent,
            coupon.status,
            coupon.created_at,
            coupon.redeemed_at,
            coupon.redeemed_order_id,
        ),
    )


def redeem_coupon(conn: sqlite3.Connection, coupon_id: str, order_id: str, now: str) -> bool:
    # I4: only an AVAILABLE coupon flips, so two checkouts can never both redeem it.
    cursor = conn.execute(
        "UPDATE coupons SET status = ?, redeemed_at = ?, redeemed_order_id = ? "
        "WHERE id = ? AND status = ?",
        (CouponStatus.REDEEMED, now, order_id, coupon_id, CouponStatus.AVAILABLE),
    )
    return cursor.rowcount == 1
