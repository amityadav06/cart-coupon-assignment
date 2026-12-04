# Checkout Service

Backend-only HTTP service for an ecommerce store: carts, idempotent checkout, and
"every Nth order unlocks an X% coupon" rewards, with an admin sales report.
Built with FastAPI and SQLite. Correctness under retries, concurrency and failure is the
focus; see [DECISIONS.md](DECISIONS.md).

> Work in progress. Full setup, endpoint examples and time spent are added in the final phase.

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

## Checks

```bash
pytest -q
ruff check . && ruff format --check .
mypy
```
