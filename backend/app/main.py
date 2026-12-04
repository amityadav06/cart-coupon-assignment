from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.deps import ConnDep
from app.api.errors import add_error_handlers
from app.api.routes import api_router
from app.core.config import Settings
from app.core.log import add_request_id_middleware, configure_logging
from app.db.database import connect, init_db
from app.payments import FakePaymentGateway, PaymentGateway


# Tests inject their own settings (temp database) and payment gateway.
def create_app(
    settings: Settings | None = None, payment_gateway: PaymentGateway | None = None
) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        conn = connect(settings.database_path, settings.db_busy_timeout_ms)
        try:
            init_db(conn, seed=settings.seed_on_startup)
        finally:
            conn.close()
        yield

    app = FastAPI(title="Checkout Service", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.payment_gateway = payment_gateway or FakePaymentGateway()
    add_request_id_middleware(app)
    add_error_handlers(app)
    app.include_router(api_router)

    @app.get("/health", tags=["health"])
    def health(conn: ConnDep) -> dict[str, str]:
        conn.execute("SELECT 1")
        return {"status": "ok", "database": "ok"}

    return app


app = create_app()
