"""HTTP routes for the product catalogue."""

from fastapi import APIRouter

from app.api.deps import ConnectionDep
from app.schemas.errors import error_responses
from app.schemas.products import ProductResponse
from app.services import product_service

router = APIRouter(prefix="/products", tags=["products"])


@router.get("")
def list_products(conn: ConnectionDep) -> list[ProductResponse]:
    """List all products with current price and stock."""
    return [ProductResponse.model_validate(p) for p in product_service.list_products(conn)]


@router.get("/{product_id}", responses=error_responses(404))
def get_product(product_id: str, conn: ConnectionDep) -> ProductResponse:
    """Get one product."""
    return ProductResponse.model_validate(product_service.get_product(conn, product_id))
