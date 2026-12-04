# Checkout & Rewards Service

An ecommerce backend: carts, idempotent checkout, and "every Nth order unlocks an X% coupon",
plus an admin sales report. The focus is correctness under retries, concurrency and failure;
the reasoning is in [DECISIONS.md](DECISIONS.md). A minimal React frontend exercises the API.

- **Backend:** Python 3.11+, FastAPI, SQLite (stdlib `sqlite3`, no ORM), pytest, ruff, mypy --strict
- **Frontend:** Vite + React + TypeScript, no UI framework

## Prerequisites

- Python 3.11+ whose bundled SQLite is 3.37+ (`python3 -c "import sqlite3; print(sqlite3.sqlite_version)"`)
- Node 20+ (frontend only)

## Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # optional; defaults are fine
uvicorn app.main:app --reload --port 8000
```

API docs (OpenAPI): http://localhost:8000/docs

On startup the schema is created and 6 demo products are seeded. Seeding is idempotent:
restarting never resets stock or prices. Delete `backend/data/` to start fresh.

### Configuration (`backend/.env`)

| Variable | Default | Meaning |
|---|---|---|
| `COUPON_EVERY_N_ORDERS` | 5 | Every Nth successful order unlocks one coupon milestone (>= 1) |
| `COUPON_DISCOUNT_PERCENT` | 10 | Percent off for newly generated coupons (1–100) |
| `DATABASE_PATH` | `data/checkout.db` | SQLite file |
| `DB_BUSY_TIMEOUT_MS` | 5000 | Wait for the write lock this long, then return 503 |
| `MAX_QTY_PER_LINE` | 100 | Max quantity of one product in a cart |
| `SEED_ON_STARTUP` | true | Insert demo products if missing |
| `LOG_LEVEL` | INFO | Python logging level |

Invalid values stop the app at startup with a clear validation error.

### Tests and checks

```bash
cd backend
pytest -q
ruff check . && ruff format --check . && mypy
```

81 tests, including real concurrency tests (threads released together by a barrier, each
request on its own connection to a temp-file database).

## Frontend

```bash
cd frontend
npm install
npm run dev                   # http://localhost:5173, proxies /api to localhost:8000
```

`npm run build` type-checks and builds. Shop: add products, change quantities, apply a coupon,
check out. Admin: report, progress towards the next coupon milestone, generate coupon, copy a
code or send it straight to the shop with "Use in shop".

To try the coupon flow quickly, start the backend with `COUPON_EVERY_N_ORDERS=1` (or delete
`backend/data/checkout.db` for a fresh store). A coupon is single-use, so once redeemed it
stays "Redeemed" and the next one unlocks at the next milestone.

## API

All money is integer cents. Errors always look like
`{"error": {"code", "message", "details", "request_id"}}`; clients branch on `code`.

Full request/response schemas are in the OpenAPI docs at http://localhost:8000/docs.

| Method | Path | Request | Success | Important errors |
|---|---|---|---|---|
| GET | `/health` | | 200 `{status, database}` | |
| GET | `/products` | | 200 `Product[]` | |
| GET | `/products/{id}` | | 200 `Product` | 404 `PRODUCT_NOT_FOUND` |
| POST | `/carts` | | 201 `Cart` | |
| GET | `/carts/{id}` | | 200 `Cart`: lines at current prices, `price_changed` per line, subtotal | 404 `CART_NOT_FOUND` |
| POST | `/carts/{id}/items` | `{product_id, quantity}` | 201 new line, 200 merged into an existing line | 404 `CART_NOT_FOUND`/`PRODUCT_NOT_FOUND`, 409 `CART_NOT_OPEN`, 409 `INSUFFICIENT_STOCK`, 422 `VALIDATION_ERROR` |
| PATCH | `/carts/{id}/items/{product_id}` | `{quantity}` (> 0) | 200 `Cart` | 404 `CART_ITEM_NOT_FOUND`, 409 `CART_NOT_OPEN`, 409 `INSUFFICIENT_STOCK`, 422 |
| DELETE | `/carts/{id}/items/{product_id}` | | 200 `Cart` | 404 `CART_ITEM_NOT_FOUND`, 409 `CART_NOT_OPEN` |
| POST | `/carts/{id}/checkout` | header `Idempotency-Key`; body `{coupon_code?, expected_total_cents?}` | 201 `Order`; 200 + `Idempotent-Replayed: true` on a retry | 400 `IDEMPOTENCY_KEY_REQUIRED`, 404 `CART_NOT_FOUND`, 409 `CART_ALREADY_CHECKED_OUT`, 422 `CART_EMPTY`, 409 `INSUFFICIENT_STOCK` (every failing line in `details`), 422 `COUPON_NOT_FOUND`, 409 `COUPON_ALREADY_REDEEMED`, 409 `PRICE_CHANGED`, 422 `IDEMPOTENCY_KEY_REUSED`, 402 `PAYMENT_FAILED` |
| GET | `/orders/{id}` | | 200 `Order`: item snapshot, subtotal, discount, total, coupon | 404 `ORDER_NOT_FOUND` |
| POST | `/admin/coupons/generate` | | 201 `Coupon` | 409 `NO_ELIGIBLE_MILESTONE` |
| GET | `/admin/coupons` | | 200 `Coupon[]` with status | |
| GET | `/admin/coupons/progress` | | 200 orders so far, next milestone, claimable milestone | |
| GET | `/admin/report` | | 200 `Report` (read-only) | |

Any endpoint can return 503 `SERVICE_BUSY` with `Retry-After` when the database lock wait times
out, and 500 `INTERNAL_ERROR` with a generic message. Everything under `/admin/*` is an
**administrative** operation.

`/admin/*` has no authentication in this exercise; in production it must sit behind admin auth.

### Walkthrough with curl

```bash
API=http://localhost:8000
id() { python3 -c "import sys, json; print(json.load(sys.stdin)['$1'])"; }

CART=$(curl -s -X POST $API/carts | id id)
curl -s -X POST $API/carts/$CART/items -H 'Content-Type: application/json' \
  -d '{"product_id": "p-4", "quantity": 2}'

# Checkout. Sending the same request again with the same key replays the order
# (200, Idempotent-Replayed: true) with no second charge or stock change.
curl -s -i -X POST $API/carts/$CART/checkout -H 'Idempotency-Key: order-123'
curl -s -i -X POST $API/carts/$CART/checkout -H 'Idempotency-Key: order-123'
```

Coupon flow (after N successful orders):

```bash
CODE=$(curl -s -X POST $API/admin/coupons/generate | id code)
CART=$(curl -s -X POST $API/carts | id id)
curl -s -X POST $API/carts/$CART/items -H 'Content-Type: application/json' \
  -d '{"product_id": "p-1", "quantity": 1}'
curl -s -X POST $API/carts/$CART/checkout -H 'Idempotency-Key: order-124' \
  -H 'Content-Type: application/json' -d "{\"coupon_code\": \"$CODE\"}"
curl -s $API/admin/report
```

## Layout

```
backend/app/
  main.py          app factory, startup, /health
  core/            config, errors, logging
  db/              connection + transactions (database.py), seed.py, schema.sql
  api/             deps, error handlers, routes/{products,carts,orders,admin}.py
  services/        carts, checkout, admin: business rules and transaction boundaries
  repositories/    all SQL, one module per resource (product, cart, order, coupon, report)
  models/          enums and internal records (cart, coupon, order)
  schemas/         request/response models (product, cart, order, coupon, report, error)
  utils.py         timestamps and ids
  pricing.py       pure money and pricing rules
  payments.py      PaymentGateway protocol + fake gateway
backend/tests/     unit/ and integration/ (cart, checkout, concurrency, coupons, report, infrastructure)
frontend/src/
  api/             fetch client + one function per endpoint
  components/      Layout, ProductCard, CartPanel, OrderReceipt, CopyButton, ToastProvider
  hooks/           useCart (cart state + idempotent checkout), useToast
  pages/           ShopPage, AdminPage (routed with react-router)
  types/  utils/  styles/
```

## Time spent

About 3.5 hours of implementation by commit timestamps (first commit 18:42, last 22:03), plus
time before the first commit spent writing the spec and resolving the ambiguities.

## Not done (and how to finish)

- **Admin auth:** add an API-key or OAuth dependency on the `/admin` router.
- **Coupon expiry:** add `expires_at` to `coupons`, reject expired codes in `_redeemable_coupon`.
- **Idempotency key TTL:** a periodic job deleting `idempotency_keys` older than e.g. 24h.
- **Real payments:** authorise-then-capture outside the DB lock (see DECISIONS.md §3.8).
- **Pagination** for `/admin/coupons` and an order list endpoint.
- **Abandoned carts** are never cleaned up; a TTL job could delete old OPEN carts.
