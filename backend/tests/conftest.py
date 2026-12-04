# Each test gets its own temp-file database. A file (not :memory:) lets several
# connections share it, which the concurrency tests need.
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.database import connect, init_db
from app.main import create_app
from tests.utils import RecordingPaymentGateway


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        coupon_every_n_orders=3,
        coupon_discount_percent=10,
        database_path=tmp_path / "test.db",
        db_busy_timeout_ms=5000,
        max_qty_per_line=100,
        seed_on_startup=True,
        log_level="WARNING",
    )


@pytest.fixture
def conn(settings: Settings) -> Iterator[sqlite3.Connection]:
    connection = connect(settings.database_path)
    init_db(connection, seed=True)
    yield connection
    connection.close()


@pytest.fixture
def gateway() -> RecordingPaymentGateway:
    return RecordingPaymentGateway()


@pytest.fixture
def client(settings: Settings, gateway: RecordingPaymentGateway) -> Iterator[TestClient]:
    with TestClient(create_app(settings, gateway)) as test_client:
        yield test_client


# Returns 500 responses instead of re-raising server errors.
@pytest.fixture
def lenient_client(settings: Settings, gateway: RecordingPaymentGateway) -> Iterator[TestClient]:
    with TestClient(create_app(settings, gateway), raise_server_exceptions=False) as test_client:
        yield test_client
