"""Application factory: wiring, logging and startup (schema + seed)."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import (
    routes_carts,
    routes_checkout,
    routes_health,
    routes_orders,
    routes_products,
)
from app.api.error_handlers import install_error_handlers
from app.api.middleware import install_request_id_middleware
from app.config import Settings, load_settings
from app.db.connection import connect, init_schema
from app.db.seed import seed_products
from app.observability import configure_logging
from app.payments.gateway import FakePaymentGateway, PaymentGateway

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None, payment_gateway: PaymentGateway | None = None
) -> FastAPI:
    """Build the FastAPI app. Tests inject their own Settings (e.g. a temp database)
    and payment gateway (e.g. one that declines)."""
    resolved_settings = settings or load_settings()
    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        _bootstrap_database(resolved_settings)
        yield

    app = FastAPI(
        title="Checkout Service",
        version="0.1.0",
        description="Carts, idempotent checkout and milestone coupons.",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.payment_gateway = payment_gateway or FakePaymentGateway()
    install_request_id_middleware(app)
    install_error_handlers(app)
    app.include_router(routes_health.router)
    app.include_router(routes_products.router)
    app.include_router(routes_carts.router)
    app.include_router(routes_checkout.router)
    app.include_router(routes_orders.router)
    return app


def _bootstrap_database(settings: Settings) -> None:
    """Create the schema and (optionally) seed demo products before serving requests."""
    conn = connect(settings.database_path)
    try:
        init_schema(conn)
        if settings.seed_on_startup:
            seed_products(conn)
    finally:
        conn.close()
    logger.info(
        "startup_complete database=%s coupon_every_n_orders=%d coupon_discount_percent=%d",
        settings.database_path,
        settings.coupon_every_n_orders,
        settings.coupon_discount_percent,
    )
