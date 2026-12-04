"""Explicit transaction boundaries. Services own transactions; nothing else opens one."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def write_transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a block atomically, holding SQLite's single write lock from the start.

    `BEGIN IMMEDIATE` takes the write lock up front. With a plain (deferred) BEGIN,
    two requests could both read "1 unit left", then both try to upgrade to a write
    lock and one fails late with "database is locked". Taking the lock first means
    check-then-act sequences in one transaction can never interleave with another.

    If BEGIN itself times out waiting for the lock, sqlite3.OperationalError is raised
    before anything changed; the API maps it to 503 SERVICE_BUSY.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        # I5: any failure, including a domain error raised mid-checkout, undoes every
        # write in this block. Some SQLite errors already roll back on their own, so
        # only issue ROLLBACK if a transaction is still open.
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


@contextmanager
def read_transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run several reads against one consistent snapshot (used by the report, I10).

    In WAL mode a read transaction sees the database as of its first read and ignores
    later commits, so totals computed from several queries always agree.
    """
    conn.execute("BEGIN")
    try:
        yield conn
    finally:
        if conn.in_transaction:
            conn.execute("COMMIT")
