from fastapi import APIRouter

from app.api.routes import admin, carts, orders, products

api_router = APIRouter()
api_router.include_router(products.router)
api_router.include_router(carts.router)
api_router.include_router(orders.router)
api_router.include_router(admin.router)
