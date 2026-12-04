from typing import Annotated

from fastapi import APIRouter, Body, Header, Response

from app.api.deps import ConnDep, GatewayDep, SettingsDep
from app.core.errors import DomainError, ErrorCode
from app.schemas.cart import AddItemRequest, Cart, UpdateItemRequest
from app.schemas.error import error_responses
from app.schemas.order import CheckoutRequest, Order
from app.services import carts
from app.services.checkout import checkout

router = APIRouter(prefix="/carts", tags=["carts"])


@router.post("", status_code=201)
def create_cart(conn: ConnDep) -> Cart:
    return carts.create_cart(conn)


@router.get("/{cart_id}", responses=error_responses(404))
def get_cart(cart_id: str, conn: ConnDep) -> Cart:
    return carts.get_cart(conn, cart_id)


# 201 when a new line is created, 200 when merged into an existing line.
@router.post("/{cart_id}/items", status_code=201, responses=error_responses(404, 409, 422))
def add_item(
    cart_id: str, body: AddItemRequest, response: Response, conn: ConnDep, settings: SettingsDep
) -> Cart:
    result = carts.add_item(
        conn, cart_id, body.product_id, body.quantity, settings.max_qty_per_line
    )
    if not result.created:
        response.status_code = 200
    return result.cart


@router.patch("/{cart_id}/items/{product_id}", responses=error_responses(404, 409, 422))
def update_item(
    cart_id: str, product_id: str, body: UpdateItemRequest, conn: ConnDep, settings: SettingsDep
) -> Cart:
    return carts.update_item(conn, cart_id, product_id, body.quantity, settings.max_qty_per_line)


@router.delete("/{cart_id}/items/{product_id}", responses=error_responses(404, 409))
def remove_item(cart_id: str, product_id: str, conn: ConnDep) -> Cart:
    return carts.remove_item(conn, cart_id, product_id)


# 201 for a new order; 200 + Idempotent-Replayed: true when the same key and
# request already succeeded (identical body).
@router.post(
    "/{cart_id}/checkout",
    status_code=201,
    responses=error_responses(400, 402, 404, 409, 422, 503),
)
def checkout_cart(
    cart_id: str,
    response: Response,
    conn: ConnDep,
    gateway: GatewayDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    body: Annotated[CheckoutRequest | None, Body()] = None,
) -> Order:
    key = (idempotency_key or "").strip()
    if not key or len(key) > 255:
        raise DomainError(ErrorCode.IDEMPOTENCY_KEY_REQUIRED, "Idempotency-Key header required.")
    result = checkout(conn, gateway, cart_id, key, body or CheckoutRequest())
    if result.replayed:
        response.status_code = 200
    response.headers["Idempotent-Replayed"] = str(result.replayed).lower()
    return result.order
