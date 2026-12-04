from fastapi import APIRouter

from app.api.deps import ConnDep
from app.schemas.error import error_responses
from app.schemas.order import Order
from app.services.checkout import get_order

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("/{order_id}", responses=error_responses(404))
def read_order(order_id: str, conn: ConnDep) -> Order:
    return get_order(conn, order_id)
