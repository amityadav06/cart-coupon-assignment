"""Per-request FastAPI dependencies."""

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request

from app.config import Settings
from app.db.connection import connect
from app.payments.gateway import PaymentGateway


def get_settings(request: Request) -> Settings:
    """Settings the app was created with (lets tests inject their own)."""
    settings: Settings = request.app.state.settings
    return settings


def get_connection(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Iterator[sqlite3.Connection]:
    """Open one connection for this request and always close it afterwards.

    Connections are never shared across requests or threads, so one request's
    transaction can never leak into another's.
    """
    conn = connect(settings.database_path)
    try:
        yield conn
    finally:
        conn.close()


def get_payment_gateway(request: Request) -> PaymentGateway:
    """The gateway the app was created with (tests inject a failing one)."""
    gateway: PaymentGateway = request.app.state.payment_gateway
    return gateway


ConnectionDep = Annotated[sqlite3.Connection, Depends(get_connection)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
PaymentGatewayDep = Annotated[PaymentGateway, Depends(get_payment_gateway)]
