import sqlite3

from fastapi.testclient import TestClient

from tests.utils import cart_with, checkout, insert_coupon, place_orders, set_stock


def test_empty_report_is_all_zeros(client: TestClient) -> None:
    assert client.get("/admin/report").json() == {
        "total_orders": 0,
        "quantity_sold_by_product": [],
        "gross_revenue_cents": 0,
        "total_discounts_cents": 0,
        "net_revenue_cents": 0,
        "coupons": {"generated": 0, "available": 0, "redeemed": 0},
    }


def test_report_reconciliation(client: TestClient, conn: sqlite3.Connection) -> None:
    place_orders(client, 3)  # 3 x 999
    code = client.post("/admin/coupons/generate").json()["code"]  # 10%
    insert_coupon(conn, "HALF", 50)
    checkout(client, cart_with(client, {"p-1": 1, "p-6": 3}), "a", {"coupon_code": code})  # 8014
    checkout(client, cart_with(client, {"p-4": 2}), "b", {"coupon_code": "HALF"})  # 1998
    failed_cart = cart_with(client, {"p-3": 2})
    set_stock(conn, "p-3", 1)
    assert checkout(client, failed_cart, "c").status_code == 409  # must not count

    report = client.get("/admin/report").json()

    assert report["total_orders"] == 5
    assert report["gross_revenue_cents"] == 2997 + 8014 + 1998
    assert report["total_discounts_cents"] == 801 + 999  # 801.4 and 999 after rounding
    assert report["net_revenue_cents"] == report["gross_revenue_cents"] - 1800
    assert report["quantity_sold_by_product"] == [
        {
            "product_id": "p-1",
            "product_name": "Mechanical Keyboard",
            "quantity_sold": 1,
            "revenue_cents": 7999,
        },
        {
            "product_id": "p-4",
            "product_name": "USB-C Cable",
            "quantity_sold": 5,
            "revenue_cents": 4995,
        },
        {"product_id": "p-6", "product_name": "Sticker", "quantity_sold": 3, "revenue_cents": 15},
    ]
    assert report["coupons"] == {"generated": 2, "available": 0, "redeemed": 2}
    assert len(client.get("/admin/coupons").json()) == 2


def test_report_is_read_only(client: TestClient, conn: sqlite3.Connection) -> None:
    place_orders(client, 3)
    before = list(conn.iterdump())
    client.get("/admin/report")
    client.get("/admin/report")
    assert list(conn.iterdump()) == before
