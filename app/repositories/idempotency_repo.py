"""SQL for idempotency_keys. No business decisions here."""

import sqlite3

from app.domain.models import IdempotencyRecord


def get_record(conn: sqlite3.Connection, key: str) -> IdempotencyRecord | None:
    """Load the completed checkout stored under `key`, or None."""
    row = conn.execute(
        "SELECT key, request_hash, order_id, created_at FROM idempotency_keys WHERE key = ?",
        (key,),
    ).fetchone()
    if row is None:
        return None
    return IdempotencyRecord(
        key=row["key"],
        request_hash=row["request_hash"],
        order_id=row["order_id"],
        created_at=row["created_at"],
    )


def insert_record(conn: sqlite3.Connection, record: IdempotencyRecord) -> None:
    """Store a completed checkout. The primary key rejects a second row for one key."""
    conn.execute(
        "INSERT INTO idempotency_keys (key, request_hash, order_id, created_at) "
        "VALUES (?, ?, ?, ?)",
        (record.key, record.request_hash, record.order_id, record.created_at),
    )
