"""Liveness/readiness endpoint."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import ConnectionDep

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Health check result."""

    status: str
    database: str


@router.get("/health")
def health(conn: ConnectionDep) -> HealthResponse:
    """Report that the service is up and the database answers a query."""
    conn.execute("SELECT 1").fetchone()
    return HealthResponse(status="ok", database="ok")
