"""HTTP routes for carts. Parse, call the service, shape the response; no business logic."""

from http import HTTPStatus

from fastapi import APIRouter, Response

from app.api.deps import ConnectionDep, SettingsDep
from app.schemas.carts import AddCartItemRequest, CartResponse, UpdateCartItemRequest
from app.schemas.errors import error_responses
from app.services import cart_service

router = APIRouter(prefix="/carts", tags=["carts"])


@router.post("", status_code=HTTPStatus.CREATED)
def create_cart(conn: ConnectionDep) -> CartResponse:
    """Create an empty cart."""
    return CartResponse.model_validate(cart_service.create_cart(conn))


@router.get("/{cart_id}", responses=error_responses(404))
def get_cart(cart_id: str, conn: ConnectionDep) -> CartResponse:
    """View a cart at current prices, with `price_changed` flags per line."""
    return CartResponse.model_validate(cart_service.get_cart(conn, cart_id))


@router.post(
    "/{cart_id}/items",
    status_code=HTTPStatus.CREATED,
    responses={
        HTTPStatus.OK.value: {"description": "Merged into an existing line"},
        **error_responses(404, 409, 422),
    },
)
def add_item(
    cart_id: str,
    body: AddCartItemRequest,
    response: Response,
    conn: ConnectionDep,
    settings: SettingsDep,
) -> CartResponse:
    """Add a product. 201 if a new line was created, 200 if merged into an existing one."""
    result = cart_service.add_item(
        conn, cart_id, body.product_id, body.quantity, settings.max_qty_per_line
    )
    if not result.line_created:
        response.status_code = HTTPStatus.OK
    return CartResponse.model_validate(result.cart)


@router.patch("/{cart_id}/items/{product_id}", responses=error_responses(404, 409, 422))
def update_item(
    cart_id: str,
    product_id: str,
    body: UpdateCartItemRequest,
    conn: ConnectionDep,
    settings: SettingsDep,
) -> CartResponse:
    """Set a line's quantity."""
    cart = cart_service.update_item(
        conn, cart_id, product_id, body.quantity, settings.max_qty_per_line
    )
    return CartResponse.model_validate(cart)


@router.delete("/{cart_id}/items/{product_id}", responses=error_responses(404, 409))
def remove_item(cart_id: str, product_id: str, conn: ConnectionDep) -> CartResponse:
    """Remove a line and return the updated cart."""
    return CartResponse.model_validate(cart_service.remove_item(conn, cart_id, product_id))
