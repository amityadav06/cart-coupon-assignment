import sqlite3

from app.models.coupon import CouponStatus
from app.schemas.report import CouponCounts, ProductSales, Report


# Read-only, derived from orders, order_items and coupons only (I10).
def sales_report(conn: sqlite3.Connection) -> Report:
    orders = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(subtotal_cents), 0), COALESCE(SUM(discount_cents), 0), "
        "COALESCE(SUM(total_cents), 0) FROM orders"
    ).fetchone()
    products = conn.execute(
        "SELECT product_id, MAX(product_name) AS product_name, SUM(quantity) AS quantity_sold, "
        "SUM(line_total_cents) AS revenue_cents FROM order_items "
        "GROUP BY product_id ORDER BY product_id"
    ).fetchall()
    coupons = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(status = ?), 0), COALESCE(SUM(status = ?), 0) FROM coupons",
        (CouponStatus.AVAILABLE, CouponStatus.REDEEMED),
    ).fetchone()
    return Report(
        total_orders=orders[0],
        quantity_sold_by_product=[ProductSales.model_validate(dict(row)) for row in products],
        gross_revenue_cents=orders[1],
        total_discounts_cents=orders[2],
        net_revenue_cents=orders[3],
        coupons=CouponCounts(generated=coupons[0], available=coupons[1], redeemed=coupons[2]),
    )
