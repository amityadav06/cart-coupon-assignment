"""Per-request FastAPI dependencies."""

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request

from app.config import Settings
from app.db.connection import connect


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


ConnectionDep = Annotated[sqlite3.Connection, Depends(get_connection)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
