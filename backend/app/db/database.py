import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import resources
from pathlib import Path

from app.db.seed import SEED_PRODUCTS

MIN_SQLITE_VERSION = (3, 37, 0)  # STRICT tables


def connect(path: Path, busy_timeout_ms: int = 5000) -> sqlite3.Connection:
    # isolation_level=None: autocommit mode, we issue BEGIN/COMMIT ourselves.
    # check_same_thread=False: FastAPI may open and close it on different threads,
    # but a connection is only ever used by one request.
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
    return conn


def init_db(conn: sqlite3.Connection, seed: bool) -> None:
    if sqlite3.sqlite_version_info < MIN_SQLITE_VERSION:
        raise RuntimeError(f"SQLite >= 3.37 required, found {sqlite3.sqlite_version}")
    conn.executescript(resources.files("app.db").joinpath("schema.sql").read_text())
    if seed:
        with write_transaction(conn):
            # DO NOTHING so a restart never resets stock or prices
            conn.executemany(
                "INSERT INTO products (id, name, unit_price_cents, stock_quantity) "
                "VALUES (?, ?, ?, ?) ON CONFLICT (id) DO NOTHING",
                SEED_PRODUCTS,
            )


@contextmanager
def write_transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    # IMMEDIATE takes the single write lock up front, so check-then-act blocks
    # can never interleave and never fail late on a lock upgrade.
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:  # I5: any error undoes every write
            conn.execute("ROLLBACK")
        raise


@contextmanager
def read_transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    # One WAL snapshot for several reads, so figures always agree (I10).
    conn.execute("BEGIN")
    try:
        yield conn
    finally:
        if conn.in_transaction:
            conn.execute("COMMIT")
