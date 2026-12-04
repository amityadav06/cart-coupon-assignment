# All SQL lives here: parameterised queries, explicit columns, no business decisions.
import sqlite3

from app.models import CartLine, CartRecord, CartStatus, CouponStatus, IdempotencyRecord
from app.schemas import Coupon, CouponCounts, Order, OrderItem, Product, ProductSales, Report

_PRODUCT_COLUMNS = "id, name, unit_price_cents, stock_quantity"
_COUPON_COLUMNS = (
    "id, code, milestone, discount_percent, status, created_at, redeemed_at, redeemed_order_id"
)


# --- products ---


def get_product(conn: sqlite3.Connection, product_id: str) -> Product | None:
    row = conn.execute(
        f"SELECT {_PRODUCT_COLUMNS} FROM products WHERE id = ?", (product_id,)
    ).fetchone()
    return Product.model_validate(dict(row)) if row else None


def list_products(conn: sqlite3.Connection) -> list[Product]:
    rows = conn.execute(f"SELECT {_PRODUCT_COLUMNS} FROM products ORDER BY id").fetchall()
    return [Product.model_validate(dict(row)) for row in rows]


def decrement_stock(conn: sqlite3.Connection, product_id: str, qty: int) -> bool:
    # I1: the stock guard makes check-and-decrement one atomic statement, so two
    # buyers can never both take the last unit.
    cursor = conn.execute(
        "UPDATE products SET stock_quantity = stock_quantity - ? "
        "WHERE id = ? AND stock_quantity >= ?",
        (qty, product_id, qty),
    )
    return cursor.rowcount == 1


# --- carts ---


def insert_cart(conn: sqlite3.Connection, cart_id: str, now: str) -> None:
    conn.execute(
        "INSERT INTO carts (id, status, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (cart_id, CartStatus.OPEN, now, now),
    )


def get_cart(conn: sqlite3.Connection, cart_id: str) -> CartRecord | None:
    row = conn.execute(
        "SELECT id, status, created_at, updated_at FROM carts WHERE id = ?", (cart_id,)
    ).fetchone()
    if row is None:
        return None
    return CartRecord(row["id"], CartStatus(row["status"]), row["created_at"], row["updated_at"])


def touch_cart(conn: sqlite3.Connection, cart_id: str, now: str) -> None:
    conn.execute("UPDATE carts SET updated_at = ? WHERE id = ?", (now, cart_id))


def close_cart(conn: sqlite3.Connection, cart_id: str, now: str) -> bool:
    # I2: only an OPEN cart can be closed, so it happens at most once.
    cursor = conn.execute(
        "UPDATE carts SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
        (CartStatus.CHECKED_OUT, now, cart_id, CartStatus.OPEN),
    )
    return cursor.rowcount == 1


def get_cart_lines(conn: sqlite3.Connection, cart_id: str) -> list[CartLine]:
    # Sorted by product id: checkout decrements stock in this consistent order.
    rows = conn.execute(
        "SELECT ci.product_id, p.name, ci.quantity, ci.unit_price_at_add_cents, "
        "p.unit_price_cents, p.stock_quantity "
        "FROM cart_items ci JOIN products p ON p.id = ci.product_id "
        "WHERE ci.cart_id = ? ORDER BY ci.product_id",
        (cart_id,),
    ).fetchall()
    return [CartLine(*row) for row in rows]


def get_line_quantity(conn: sqlite3.Connection, cart_id: str, product_id: str) -> int | None:
    row = conn.execute(
        "SELECT quantity FROM cart_items WHERE cart_id = ? AND product_id = ?",
        (cart_id, product_id),
    ).fetchone()
    return int(row[0]) if row else None


def upsert_line(
    conn: sqlite3.Connection, cart_id: str, product_id: str, quantity: int, unit_price: int
) -> None:
    conn.execute(
        "INSERT INTO cart_items (cart_id, product_id, quantity, unit_price_at_add_cents) "
        "VALUES (?, ?, ?, ?) ON CONFLICT (cart_id, product_id) DO UPDATE SET "
        "quantity = excluded.quantity, unit_price_at_add_cents = excluded.unit_price_at_add_cents",
        (cart_id, product_id, quantity, unit_price),
    )


def delete_line(conn: sqlite3.Connection, cart_id: str, product_id: str) -> bool:
    cursor = conn.execute(
        "DELETE FROM cart_items WHERE cart_id = ? AND product_id = ?", (cart_id, product_id)
    )
    return cursor.rowcount == 1


# --- orders ---


def next_order_number(conn: sqlite3.Connection) -> int:
    # Safe under the write lock; order_number UNIQUE is the backstop.
    return int(conn.execute("SELECT COALESCE(MAX(order_number), 0) + 1 FROM orders").fetchone()[0])


def count_orders(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0])


def insert_order(conn: sqlite3.Connection, order: Order, coupon_id: str | None) -> None:
    conn.execute(
        "INSERT INTO orders (id, order_number, cart_id, subtotal_cents, discount_cents, "
        "total_cents, coupon_id, coupon_percent_applied, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            order.id,
            order.order_number,
            order.cart_id,
            order.subtotal_cents,
            order.discount_cents,
            order.total_cents,
            coupon_id,
            order.coupon_percent_applied,
            order.created_at,
        ),
    )
    conn.executemany(
        "INSERT INTO order_items (order_id, product_id, product_name, unit_price_cents, "
        "quantity, line_total_cents) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (
                order.id,
                i.product_id,
                i.product_name,
                i.unit_price_cents,
                i.quantity,
                i.line_total_cents,
            )
            for i in order.items
        ],
    )


def get_order(conn: sqlite3.Connection, order_id: str) -> Order | None:
    row = conn.execute(
        "SELECT o.id, o.order_number, o.cart_id, o.subtotal_cents, o.discount_cents, "
        "o.total_cents, c.code AS coupon_code, o.coupon_percent_applied, o.created_at "
        "FROM orders o LEFT JOIN coupons c ON c.id = o.coupon_id WHERE o.id = ?",
        (order_id,),
    ).fetchone()
    if row is None:
        return None
    items = conn.execute(
        "SELECT product_id, product_name, unit_price_cents, quantity, line_total_cents "
        "FROM order_items WHERE order_id = ? ORDER BY product_id",
        (order_id,),
    ).fetchall()
    return Order(**dict(row), items=[OrderItem.model_validate(dict(item)) for item in items])


# --- idempotency ---


def get_idempotency(conn: sqlite3.Connection, key: str) -> IdempotencyRecord | None:
    row = conn.execute(
        "SELECT request_hash, order_id FROM idempotency_keys WHERE key = ?", (key,)
    ).fetchone()
    return IdempotencyRecord(row["request_hash"], row["order_id"]) if row else None


def insert_idempotency(
    conn: sqlite3.Connection, key: str, request_hash: str, order_id: str, now: str
) -> None:
    conn.execute(
        "INSERT INTO idempotency_keys (key, request_hash, order_id, created_at) "
        "VALUES (?, ?, ?, ?)",
        (key, request_hash, order_id, now),
    )


# --- coupons ---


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


# --- report (read-only, derived from orders, order_items and coupons only) ---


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
