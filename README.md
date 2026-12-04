# Checkout & Rewards Service

Backend for a small store: carts, checkout, and a discount coupon unlocked after every nth order,
plus an admin report. Design choices and trade-offs are in [DECISIONS.md](DECISIONS.md).

Stack: Python 3.11+, FastAPI, SQLite (no ORM), pytest. A small React + TypeScript frontend is
included to click through the flows.

## Run the backend

Requires Python 3.11+ with SQLite 3.37+ (check with `python3 -c "import sqlite3; print(sqlite3.sqlite_version)"`).

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

- API docs (OpenAPI): http://localhost:8000/docs
- On first start the schema is created and 6 products are seeded. Restarting does not reset
  stock or prices. Delete `backend/data/` for a fresh database.
- Settings come from environment variables or `backend/.env` (see `.env.example`). The two that
  matter most are `COUPON_EVERY_N_ORDERS` (n, default 5) and `COUPON_DISCOUNT_PERCENT`
  (x, default 10). Invalid values stop the app at startup.

## Tests

```bash
cd backend
pytest -q
ruff check . && ruff format --check . && mypy
```

Concurrency tests run real threads against a temp-file database, released together by a barrier.

## Run the frontend (optional)

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api to the backend on :8000
```

Tip: start the backend with `COUPON_EVERY_N_ORDERS=1` to try coupons without placing many orders.

## API

Money is always integer cents. Every error has the same shape and clients should branch on `code`:

```json
{"error": {"code": "INSUFFICIENT_STOCK", "message": "...", "details": {...}, "request_id": "..."}}
```

| Method | Path | Success | Main errors |
|---|---|---|---|
| GET | `/products`, `/products/{id}` | 200 | 404 `PRODUCT_NOT_FOUND` |
| POST | `/carts` | 201 | |
| GET | `/carts/{id}` | 200, items at current prices with `price_changed` flags | 404 `CART_NOT_FOUND` |
| POST | `/carts/{id}/items` `{product_id, quantity}` | 201 new line, 200 merged | 404, 409 `CART_NOT_OPEN`, 409 `INSUFFICIENT_STOCK`, 422 |
| PATCH | `/carts/{id}/items/{product_id}` `{quantity}` | 200 | 404 `CART_ITEM_NOT_FOUND`, 409, 422 |
| DELETE | `/carts/{id}/items/{product_id}` | 200 | 404 `CART_ITEM_NOT_FOUND`, 409 `CART_NOT_OPEN` |
| POST | `/carts/{id}/checkout` `{coupon_code?, expected_total_cents?}` | 201, or 200 on a retry | see below |
| GET | `/orders/{id}` | 200 | 404 `ORDER_NOT_FOUND` |
| POST | `/admin/coupons/generate` | 201 | 409 `NO_ELIGIBLE_MILESTONE` |
| GET | `/admin/coupons` | 200 | |
| GET | `/admin/coupons/progress` | 200 | |
| GET | `/admin/report` | 200 | |

Checkout needs an `Idempotency-Key` header. Resending the same request with the same key returns
the original order with `Idempotent-Replayed: true`. Checkout errors:

- 400 `IDEMPOTENCY_KEY_REQUIRED`, 422 `IDEMPOTENCY_KEY_REUSED` (same key, different request)
- 409 `CART_ALREADY_CHECKED_OUT`, 422 `CART_EMPTY`
- 409 `INSUFFICIENT_STOCK` (lists every short item), 409 `PRICE_CHANGED`
- 422 `COUPON_NOT_FOUND`, 409 `COUPON_ALREADY_REDEEMED`
- 402 `PAYMENT_FAILED`

Any endpoint can return 503 `SERVICE_BUSY` (with `Retry-After`) if the database is locked for too
long. Everything under `/admin` is an admin operation; there is no auth in this exercise.

### Example

```bash
API=http://localhost:8000
CART=$(curl -s -X POST $API/carts | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
curl -s -X POST $API/carts/$CART/items -H 'Content-Type: application/json' \
  -d '{"product_id": "p-4", "quantity": 2}'

# run this twice: the second call replays the same order (200) without charging again
curl -s -i -X POST $API/carts/$CART/checkout -H 'Idempotency-Key: order-123'

# after n orders, generate a coupon and pass it at checkout as {"coupon_code": "..."}
curl -s -X POST $API/admin/coupons/generate
curl -s $API/admin/report
```

## Time spent

About 4 hours.

## Not done

- Admin authentication (add an auth dependency on the `/admin` router).
- Coupon expiry (an `expires_at` column, checked when the coupon is redeemed).
- Cleanup of old idempotency keys and abandoned carts.
- A real payment provider (see DECISIONS.md).
- Pagination on list endpoints.
