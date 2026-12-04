"""HTTP route for checkout. Validates the Idempotency-Key header, then calls the service."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Body, Header, Response

from app.api.deps import ConnectionDep, PaymentGatewayDep
from app.errors import IdempotencyKeyRequired
from app.schemas.errors import error_responses
from app.schemas.orders import CheckoutRequest, OrderResponse
from app.services.checkout_service import CheckoutCommand, checkout

router = APIRouter(tags=["checkout"])

IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"
REPLAYED_HEADER = "Idempotent-Replayed"
MAX_IDEMPOTENCY_KEY_LENGTH = 255


@router.post(
    "/carts/{cart_id}/checkout",
    status_code=HTTPStatus.CREATED,
    responses={
        HTTPStatus.OK.value: {"description": "Replay of an earlier identical checkout"},
        **error_responses(400, 402, 404, 409, 422, 503),
    },
)
def checkout_cart(
    cart_id: str,
    response: Response,
    conn: ConnectionDep,
    gateway: PaymentGatewayDep,
    idempotency_key: Annotated[str | None, Header(alias=IDEMPOTENCY_KEY_HEADER)] = None,
    body: Annotated[CheckoutRequest | None, Body()] = None,
) -> OrderResponse:
    """Place the order for a cart. Requires an Idempotency-Key header.

    201 on a new order. 200 with `Idempotent-Replayed: true` when the same key and the
    same request already succeeded; the body is identical to the original response.
    """
    key = _require_idempotency_key(idempotency_key)
    request = body or CheckoutRequest()
    result = checkout(
        conn,
        gateway,
        CheckoutCommand(
            cart_id=cart_id,
            idempotency_key=key,
            expected_total_cents=request.expected_total_cents,
        ),
    )
    if result.replayed:
        response.status_code = HTTPStatus.OK
    response.headers[REPLAYED_HEADER] = "true" if result.replayed else "false"
    return OrderResponse.model_validate(result.order)


def _require_idempotency_key(value: str | None) -> str:
    key = (value or "").strip()
    if not key or len(key) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise IdempotencyKeyRequired()
    return key
