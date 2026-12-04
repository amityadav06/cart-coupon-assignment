"""HTTP route for reading orders."""

from fastapi import APIRouter

from app.api.deps import ConnectionDep
from app.schemas.errors import error_responses
from app.schemas.orders import OrderResponse
from app.services import order_service

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("/{order_id}", responses=error_responses(404))
def get_order(order_id: str, conn: ConnectionDep) -> OrderResponse:
    """The full order snapshot: items, subtotal, discount, total and coupon."""
    return OrderResponse.model_validate(order_service.get_order(conn, order_id))
