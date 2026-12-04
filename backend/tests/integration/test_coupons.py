# Settings: a coupon milestone every 3 orders, 10% off.
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.utils import (
    RecordingPaymentGateway,
    cart_with,
    checkout,
    error_code,
    insert_coupon,
    place_orders,
    stock,
)


def _generate(client: TestClient) -> tuple[int, dict[str, object]]:
    response = client.post("/admin/coupons/generate")
    return response.status_code, response.json()


def test_coupon_milestone_rules(client: TestClient) -> None:
    status, body = _generate(client)
    assert (status, body["error"]["code"]) == (409, "NO_ELIGIBLE_MILESTONE")  # type: ignore[index]

    place_orders(client, 3)
    status, coupon = _generate(client)
    assert (status, coupon["milestone"], coupon["discount_percent"]) == (201, 1, 10)
    assert coupon["status"] == "AVAILABLE"
    assert _generate(client)[0] == 409  # once per milestone

    place_orders(client, 4)  # 7 orders: milestone 2 reached
    assert _generate(client)[1]["milestone"] == 2
    assert _generate(client)[0] == 409
    assert [c["milestone"] for c in client.get("/admin/coupons").json()] == [1, 2]


def test_several_milestones_can_be_claimed_in_order(client: TestClient) -> None:
    place_orders(client, 7)
    assert [_generate(client)[0] for _ in range(3)] == [201, 201, 409]
    assert [c["milestone"] for c in client.get("/admin/coupons").json()] == [1, 2]


@pytest.mark.parametrize(("every_n", "expected"), [(1, [201, 201, 409]), (1000, [409])])
def test_n_equals_one_and_large_n(settings: Settings, every_n: int, expected: list[int]) -> None:
    with TestClient(
        create_app(settings.model_copy(update={"coupon_every_n_orders": every_n}))
    ) as c:
        place_orders(c, 2)
        assert [c.post("/admin/coupons/generate").status_code for _ in expected] == expected


def test_checkout_with_coupon(
    client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:
    place_orders(client, 3)
    code = _generate(client)[1]["code"]
    gateway.charges.clear()
    cart_id = cart_with(client, {"p-4": 1, "p-6": 1})  # 999 + 5 = 1004

    order = checkout(client, cart_id, "key-1", {"coupon_code": code}).json()

    # 10% of 1004 = 100.4 -> 100, rounded once on the subtotal
    assert (order["subtotal_cents"], order["discount_cents"], order["total_cents"]) == (
        1004,
        100,
        904,
    )
    assert (order["coupon_code"], order["coupon_percent_applied"]) == (code, 10)
    assert gateway.charges == [904]
    coupon = client.get("/admin/coupons").json()[0]
    assert (coupon["status"], coupon["redeemed_order_id"]) == ("REDEEMED", order["id"])


def test_unknown_and_redeemed_coupons(client: TestClient, conn: sqlite3.Connection) -> None:
    insert_coupon(conn, "ONCE", 10)
    checkout(client, cart_with(client, {"p-4": 1}), "k1", {"coupon_code": "ONCE"})
    cart_id = cart_with(client, {"p-4": 1})

    unknown = checkout(client, cart_id, "k2", {"coupon_code": "NOPE"})
    used = checkout(client, cart_id, "k3", {"coupon_code": "ONCE"})

    assert (unknown.status_code, error_code(unknown)) == (422, "COUPON_NOT_FOUND")
    assert (used.status_code, error_code(used)) == (409, "COUPON_ALREADY_REDEEMED")
    assert stock(conn, "p-4") == 199  # only the first order took stock


def test_failed_checkout_preserves_coupon_and_stock(
    client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:
    insert_coupon(conn, "SAVE", 10)
    cart_id = cart_with(client, {"p-3": 2})
    gateway.decline = True

    assert checkout(client, cart_id, "key-1", {"coupon_code": "SAVE"}).status_code == 402
    coupon = conn.execute("SELECT status FROM coupons WHERE code = 'SAVE'").fetchone()[0]
    assert (coupon, stock(conn, "p-3")) == ("AVAILABLE", 3)

    gateway.decline = False
    retried = checkout(client, cart_id, "key-1", {"coupon_code": "SAVE"})
    assert (retried.status_code, retried.json()["coupon_code"]) == (201, "SAVE")


def test_full_discount_coupon_totals_zero_without_charge(
    client: TestClient, conn: sqlite3.Connection, gateway: RecordingPaymentGateway
) -> None:
    insert_coupon(conn, "FREE", 100)
    order = checkout(client, cart_with(client, {"p-1": 1}), "k", {"coupon_code": "FREE"}).json()
    assert (order["discount_cents"], order["total_cents"]) == (7999, 0)
    assert gateway.charges == []


def test_coupon_percent_is_fixed_at_generation(client: TestClient) -> None:
    place_orders(client, 3)
    code = _generate(client)[1]["code"]
    client.app.state.settings.coupon_discount_percent = 50  # type: ignore[attr-defined]

    order = checkout(client, cart_with(client, {"p-4": 1}), "k", {"coupon_code": code}).json()

    assert order["coupon_percent_applied"] == 10


def test_redeemed_coupon_order_still_counts_toward_milestones(client: TestClient) -> None:
    place_orders(client, 3)
    code = _generate(client)[1]["code"]
    checkout(client, cart_with(client, {"p-4": 1}), "k", {"coupon_code": code})
    place_orders(client, 2)  # 3 + 1 (with coupon) + 2 = 6 orders
    assert _generate(client)[1]["milestone"] == 2


def test_coupon_progress_tells_admin_when_a_coupon_can_be_generated(client: TestClient) -> None:
    def progress() -> tuple[int, int | None, int]:
        body = client.get("/admin/coupons/progress").json()
        return (
            body["successful_orders"],
            body["claimable_milestone"],
            body["orders_until_next_milestone"],
        )

    assert progress() == (0, None, 3)
    place_orders(client, 4)
    assert progress() == (4, 1, 2)
    _generate(client)
    assert progress() == (4, None, 2)
