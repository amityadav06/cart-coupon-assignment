"""SQLite connection factory and schema bootstrap."""

import sqlite3
from importlib import resources
from pathlib import Path

# STRICT tables in schema.sql need SQLite 3.37+.
MIN_SQLITE_VERSION = (3, 37, 0)
BUSY_TIMEOUT_MS = 5000


def connect(database_path: Path) -> sqlite3.Connection:
    """Open a connection configured for this service. One per request, never shared.

    - `isolation_level=None` puts the driver in autocommit mode, so Python never
      opens transactions implicitly; we issue BEGIN/COMMIT ourselves (see transaction.py).
    - `check_same_thread=False` because FastAPI may run a sync dependency's setup and
      teardown on different worker threads. The connection is still used by only one
      request at a time.
    """
    _require_sqlite_version()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(database_path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # WAL lets readers see a consistent snapshot while one writer works (report reconciles).
    conn.execute("PRAGMA journal_mode=WAL")
    # SQLite does not enforce foreign keys unless asked, per connection.
    conn.execute("PRAGMA foreign_keys=ON")
    # Wait for the write lock instead of failing at once; beyond this we return 503.
    conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Create all tables if missing. Safe to run on every startup."""
    schema_sql = resources.files("app.db").joinpath("schema.sql").read_text(encoding="utf-8")
    conn.executescript(schema_sql)


def _require_sqlite_version() -> None:
    if sqlite3.sqlite_version_info < MIN_SQLITE_VERSION:
        required = ".".join(map(str, MIN_SQLITE_VERSION))
        raise RuntimeError(
            f"SQLite {required}+ is required (found {sqlite3.sqlite_version}); "
            "use a newer Python build."
        )
