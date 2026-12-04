"""Timestamps and identifiers, kept in one place so formats stay consistent."""

import uuid
from datetime import UTC, datetime


def utc_now_iso() -> str:
    """Current time as a UTC ISO-8601 string, e.g. 2026-12-04T10:15:30.123456+00:00."""
    return datetime.now(UTC).isoformat()


def new_id() -> str:
    """A fresh random identifier (uuid4) for a new entity."""
    return str(uuid.uuid4())
