from fastapi import APIRouter

from app import crud
from app.api.deps import ConnDep
from app.schemas import Product, error_responses
from app.services import carts

router = APIRouter(prefix="/products", tags=["products"])


@router.get("")
def list_products(conn: ConnDep) -> list[Product]:
    return crud.list_products(conn)


@router.get("/{product_id}", responses=error_responses(404))
def get_product(product_id: str, conn: ConnDep) -> Product:
    return carts.get_product(conn, product_id)
