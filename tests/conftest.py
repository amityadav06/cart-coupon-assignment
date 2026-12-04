"""Shared fixtures: a fresh temp-file SQLite database per test.

A temp *file* (not `:memory:`) is used because every connection to `:memory:` gets its
own private database; concurrency tests need several connections to share one.
"""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.connection import connect, init_schema
from app.db.seed import seed_products
from app.main import create_app
from tests.fakes import RecordingPaymentGateway


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings pointing at an isolated database file for this test."""
    return Settings(
        coupon_every_n_orders=3,
        coupon_discount_percent=10,
        database_path=tmp_path / "test.db",
        max_qty_per_line=100,
        seed_on_startup=True,
        log_level="WARNING",
    )


@pytest.fixture
def conn(settings: Settings) -> Iterator[sqlite3.Connection]:
    """A connection to a schema-initialised, seeded test database."""
    connection = connect(settings.database_path)
    init_schema(connection)
    seed_products(connection)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def payment_gateway() -> RecordingPaymentGateway:
    """Approves by default; tests flip `decline`/`crash` and inspect `charges`."""
    return RecordingPaymentGateway()


@pytest.fixture
def client(settings: Settings, payment_gateway: RecordingPaymentGateway) -> Iterator[TestClient]:
    """HTTP client; entering the context runs app startup (schema + seed)."""
    with TestClient(create_app(settings, payment_gateway)) as test_client:
        yield test_client
