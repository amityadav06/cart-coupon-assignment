# DECISIONS

How the checkout and rewards service stays correct under retries, concurrency and failure,
and why it is built this way.

## 1. System invariants

Each invariant has an application-level guard (for a clean error) and a database guard
(so a bug cannot corrupt data). The guards for I1–I6 and the rounding rule were mutation-checked:
each was deliberately broken and the tests went red.

| # | Invariant | Enforced by | Tested by |
|---|---|---|---|
| I1 | Stock never below zero | `repositories/product.decrement_stock`: `UPDATE ... WHERE stock_quantity >= ?`; `CHECK (stock_quantity >= 0)` | `test_oversell_concurrent`, `test_shortage_on_any_line_changes_nothing`, `test_product_constraints` |
| I2 | A cart produces at most one order | status check in checkout; `repositories/cart.close_cart` (`WHERE status = 'OPEN'`); `orders.cart_id UNIQUE` | `test_cart_checked_out_once`, `test_cart_errors`, `test_order_constraints`, `test_cart_edit_racing_checkout_...` |
| I3 | Same key + same request returns the same order, no second charge/decrement | `idempotency_keys` row written in the order transaction, looked up first | `test_retry_with_same_key_replays`, `test_concurrent_retries_with_same_key`, `test_key_reuse_with_different_request_is_422` |
| I4 | A coupon is redeemed at most once | `repositories/coupon.redeem_coupon`: `UPDATE ... WHERE status = 'AVAILABLE'` + rowcount; `orders.coupon_id UNIQUE`; `coupons.redeemed_order_id UNIQUE` | `test_coupon_double_redeem_concurrent`, `test_unknown_and_redeemed_coupons` |
| I5 | A failed checkout has no side effects | the whole checkout is one `write_transaction`; any exception rolls back | `test_payment_decline_rolls_back_then_retry_succeeds`, `test_failed_checkout_preserves_coupon_and_stock`, `test_unexpected_error_is_generic_500_and_rolls_back`, `test_expected_total_guard` |
| I6 | At most one coupon per milestone | generation under the write lock; `coupons.milestone UNIQUE` | `test_concurrent_generate_creates_one_coupon`, `test_coupon_milestone_rules`, `test_one_coupon_per_milestone` |
| I7 | Total never negative, total = subtotal − discount | `pricing.price` clamps the discount; `CHECK (total_cents = subtotal_cents - discount_cents)` | `test_full_discount_never_negative`, `test_full_discount_coupon_totals_zero_without_charge`, `test_order_constraints` |
| I8 | An order explains itself forever | `order_items` snapshots name, unit price, quantity, line total | `test_order_snapshot_survives_later_price_change` |
| I9 | Money is exact | integer cents everywhere; integer half-up rounding; `STRICT` tables reject floats | `test_percent_rounds_half_up`, `test_product_constraints` |
| I10 | Report is read-only and reconciles | one read transaction (one WAL snapshot); derived only from `orders`, `order_items`, `coupons` | `test_report_reconciliation`, `test_report_is_read_only`, `test_empty_report_is_all_zeros` |

## 2. Ambiguities and chosen semantics

- **Money:** integer cents. Discount = `(subtotal * percent + 50) // 100` (half up), on the whole
  cart subtotal, once, then `min(discount, subtotal)`.
- **Carts:** adding validates product, quantity `1..MAX_QTY_PER_LINE` and `quantity <= stock`
  (soft check). Adding an existing product merges, and the *combined* quantity is re-validated.
  No stock is reserved.
- **Price changes:** the cart shows current prices and flags `price_changed`. The stored "price at
  add" is refreshed whenever the customer changes that line, so the flag means "changed since you
  last touched this line". Checkout re-prices at the current price; the order snapshots what was charged.
- **`expected_total_cents`** (optional): if it differs from the computed total, 409 `PRICE_CHANGED`
  and nothing changes. The frontend sends it when no coupon is applied.
- **Insufficient stock at checkout:** 409 listing *every* failing line; all or nothing.
- **Coupons:** milestone `k` is reached when successful orders ≥ `k × N`. Generate creates the coupon
  for the lowest reached milestone without one (12 orders, N=5 → two calls succeed, the third is 409).
  Generation is admin-only, never automatic. The percent is copied at generation. A coupon is a
  bearer code, single use, no expiry, not combinable. Orders that used a coupon still count; failed
  checkouts create no order and so never count.
- **Idempotency:** `Idempotency-Key` required (400). Same key + same request → 200 replay with
  `Idempotent-Replayed: true` and an identical body. Same key + different request (different cart,
  coupon or expected total) → 422. Failed attempts are not stored, so the same key can be retried
  after fixing the cause. A different key for a checked-out cart → 409 `CART_ALREADY_CHECKED_OUT`.
- **Zero total** (100% coupon): no payment call is made, since there is nothing to collect.
- **Payment failure** → 402 `PAYMENT_FAILED`, everything rolled back.

## 3. Material decisions

### 3.1 Concurrency control: `BEGIN IMMEDIATE` + conditional updates

- **Context:** check-then-act sequences (is there stock? is the cart open? is the coupon unused?)
  race when two requests interleave.
- **Options:** (a) `BEGIN IMMEDIATE` on every write plus conditional `UPDATE ... WHERE`;
  (b) optimistic version columns with retry; (c) `SELECT ... FOR UPDATE` (not available in SQLite).
- **Choice:** (a).
- **Why:** SQLite has one writer at a time anyway. Taking the write lock at `BEGIN` makes every
  mutating operation serial and removes the read→write lock upgrade, which is where SQLite fails
  fast. The conditional updates and UNIQUE constraints still guard each invariant on their own.
  *Measured:* switching to a deferred `BEGIN` made all 6 concurrency tests fail with 503s (no
  invariant broke, but legitimate requests were rejected).
- **Consequences:** write throughput is one transaction at a time, fine at this scale. Readers are
  not blocked (WAL). Lock waits over `DB_BUSY_TIMEOUT_MS` return 503 with `Retry-After`.

### 3.2 Idempotency: keys table inside the order transaction

- **Context:** a client that times out does not know whether its checkout succeeded, so it
  retries. The retry must return the original order without a second charge or stock decrement.
- **Options:** (a) `idempotency_keys` row written atomically with the order; (b) cache full HTTP
  responses (e.g. in memory or Redis); (c) rely on cart status only.
- **Choice:** (a), storing a hash of the request and the order id.
- **Why:** the key and the order commit or roll back together, so there is never a key without an
  order or an order without its key. Replays rebuild the response from the stored order, so the
  body is identical. (c) cannot tell a retry from a second click with a different coupon, and it
  returns an error to a client whose first response was lost. (b) needs a second store that can
  disagree with the database.
- **Consequences:** the table grows forever (TTL cleanup deferred). The key is global, not per
  customer, since there are no customers here.

### 3.3 Re-price at checkout (with an optional expected-total guard)

- **Context:** a product's price can change between add-to-cart and checkout. Something has to
  decide which price the customer pays and whether they are told.
- **Options:** honour the price at add time, or re-price at checkout.
- **Choice:** re-price at checkout; the cart flags changes; `expected_total_cents` lets a client
  refuse a surprise.
- **Why:** prices held in carts would make price drops and rises inconsistent and could be gamed by
  stale carts. The guard keeps the customer in control without reserving a price.
- **Consequences:** a customer can see a different total at checkout; the UI shows it and the guard
  turns it into an explicit 409.

### 3.4 No stock reservation in carts

- **Context:** stock can drop (other buyers, admin changes) after an item is added. We must never
  oversell, and abandoned carts should not lock up stock.
- **Options:** reserve on add (with expiry) or check at checkout.
- **Choice:** soft check on add, authoritative conditional decrement at checkout.
- **Why:** reservations need expiry jobs and let abandoned carts block real buyers. The invariant
  (never oversell) only needs the checkout check.
- **Consequences:** two carts can hold the last unit; one checkout gets 409 `INSUFFICIENT_STOCK`.

### 3.5 Integer cents, half-up rounding on the whole cart

- **Context:** percentage discounts produce fractions of a cent; floating point gives totals like
  0.30000000000000004. The total must be exact, deterministic and never negative.
- **Options:** floats or Decimal; per-line or whole-cart discount; banker's or half-up rounding.
- **Choice:** integer cents; one half-up rounding of the whole subtotal in `pricing.py`.
- **Why:** integers are exact and simple to store in SQLite. One rounding point means the total does
  not depend on how lines are grouped (two 5¢ lines at 10%: per-line gives 2¢ off, whole-cart 1¢).
  Half-up is what customers expect.
- **Consequences:** the discount is not split per line; refunds per line would need allocation rules.

### 3.6 Coupons: bearer code, no expiry, admin-triggered per milestone

- **Context:** the brief leaves open who receives a coupon, when it is created, whether it expires,
  and how "one coupon per nth order" holds when generate is called twice at once.
- **Options:** auto-issue on the Nth order vs admin endpoint; per-customer vs bearer; expiry or not.
- **Choice:** admin generates for the lowest reached milestone without a coupon; random bearer code
  (`secrets.token_urlsafe`); no expiry.
- **Why:** matches the brief; keeping generation out of checkout keeps checkout's transaction
  smaller; milestones make "one coupon per Nth order" a unique constraint instead of a count check.
  Counting is done under the write lock, so concurrent generates cannot both claim milestone k.
- **Consequences:** a bearer code can be shared; the code is never logged. Changing N later changes
  which milestones are reached (documented, not handled).

### 3.7 Failed attempts are not cached for idempotency

- **Context:** a checkout can fail for reasons the client can fix (stock, payment, price). Should a
  retry with the same key repeat the failure or try again?
- **Options:** (a) store only successful outcomes; (b) store every outcome, failures included, and
  replay them (Stripe-style); (c) store failures with a short expiry.
- **Choice:** (a), only successful checkouts write an idempotency row.
- **Why:** a client that got 409 for stock or 402 for payment should be able to fix the cause and
  retry with the same key. Caching failures (b) would force a new key and lose retry safety; (c)
  adds a timing rule clients cannot see.
- **Consequences:** a client retrying a failure may get a different outcome; that is intended.

### 3.8 Fake payment inside the transaction vs authorise/capture saga

- **Context:** the brief needs no real payments, but a failed payment must leave no side effects
  (stock, coupon and cart unchanged), and the design should show where a real provider would fit.
- **Options:** call the gateway inside the DB transaction, or authorise outside it and capture after
  commit (saga with compensation).
- **Choice:** a `PaymentGateway` protocol with a fake that always succeeds, called inside the transaction.
- **Why:** with a fake gateway this gives exact all-or-nothing behaviour (I5) and is easy to test by
  injecting a declining or crashing gateway.
- **Consequences:** with a real provider this would hold the write lock during a network call, and a
  crash after a successful charge but before commit would charge without an order. Production would
  authorise first (passing the idempotency key to the provider), commit the order, then capture, and
  void the authorisation on failure.

### 3.9 Smaller decisions

- **Coupon redeemed before the order row is inserted** (with a deferred FK on `redeemed_order_id`),
  so a redemption race is decided by the conditional UPDATE (clean 409), not by a UNIQUE error (500).
- **Services return Pydantic schemas;** `repositories/` holds all SQL. Trivial product reads go from
  route to the product repository directly.
- **One `DomainError(code, message, **details)`** with the HTTP status derived from the code, rather
  than a class per error.

## 4. Transaction, concurrency and idempotency strategy

Checkout (`app/services/checkout.py`) runs in one `write_transaction`:

1. Look up the idempotency key: same hash → return the stored order; different hash → 422.
2. Load the cart: 404 / 409 if not OPEN / 422 if empty.
3. Validate the coupon: 422 unknown, 409 redeemed.
4. Lines come back sorted by product id (a consistent lock order, which matters on Postgres).
5. Conditional stock decrement per line; collect every shortage, then raise once.
6. Price at current prices; check `expected_total_cents`.
7. Charge the gateway (skipped for a zero total).
8. Redeem the coupon (conditional), insert the order and item snapshots, close the cart
   (conditional), insert the idempotency row.
9. Commit. Any exception at any step rolls back steps 5–8.

Cart edits also use `write_transaction` and re-check that the cart is OPEN inside it, so an edit and
a checkout of the same cart are serialised (`test_cart_edit_racing_checkout_...`). The report uses
`read_transaction`: in WAL mode all its queries see one snapshot.

Concurrency tests use a temp-file database, one connection per request, and a `threading.Barrier`
so requests really overlap. They were run repeatedly (20 and 10 consecutive runs) without flakes.

## 5. Money and rounding

All amounts are integer cents in the API, the database (`STRICT` tables reject floats) and the code.
`pricing.percent_of_cents` is the only rounding point: `(amount * percent + 50) // 100`. Line totals
are `unit_price × quantity`; the subtotal is their sum; the discount is clamped to the subtotal.
The frontend formats cents for display only.

## 6. Error model

Every error is `{"error": {"code", "message", "details", "request_id"}}`, including validation errors
(`VALIDATION_ERROR`), unknown routes (`NOT_FOUND`) and crashes (`INTERNAL_ERROR`, generic message,
stack trace only in the log). Status codes: 400 missing/invalid header, 402 payment, 404 not found,
409 state conflict (retrying unchanged won't help), 422 invalid input, 503 busy (retryable, with
`Retry-After`). `details` carries machine-readable context, e.g. every failing line for
`INSUFFICIENT_STOCK`. Every response has `X-Request-ID`; a client-supplied id is accepted only if it
is short and plain, so it cannot inject fields into the key=value logs.

## 7. Implemented vs intentionally deferred

**Implemented:** everything in the brief; idempotent checkout; coupon milestones; report; 503 busy
handling; request ids and business-event logs (`order_placed`, `checkout_rejected`,
`coupon_generated`, `coupon_redeemed`); a minimal frontend.

**Deferred:** admin authentication; coupon expiry; idempotency-key TTL cleanup; abandoned-cart
cleanup; pagination; rate limiting; real payment provider (§3.8); outbox for events; schema
migrations (the schema is created with `IF NOT EXISTS`, so existing databases are not altered).

## 8. Evolution for multiple instances and scale

- **Postgres** instead of SQLite. Keep the same conditional `UPDATE ... WHERE` statements under
  `READ COMMITTED`; they are atomic per row, so I1/I2/I4 hold without table locks. Use
  `SELECT ... FOR UPDATE` on the cart row to serialise work per cart, and lock products in
  product-id order (already done) to avoid deadlocks.
- **Unique constraints stay the final arbiter** (`orders.cart_id`, `coupons.milestone`,
  `idempotency_keys.key`); a unique violation on the idempotency key becomes "replay the winner".
- **Idempotency table** with a TTL and cleanup job; optionally scoped per customer.
- **Payments:** authorise outside the transaction with the idempotency key passed to the provider,
  commit, then capture; void on failure.
- **Outbox pattern** for "order placed" and "coupon redeemed" events.
- **Coupon milestones:** keep a counter row (or sequence) of successful orders updated in the order
  transaction instead of `COUNT(*)`, avoiding a hot scan.
- **Reporting** from a read replica or pre-aggregated tables.
- **Auth** on `/admin`, and rate limiting on checkout.

## 9. AI usage

Built with Claude Code (Claude Opus 5.5), working from a written spec (invariants, semantics,
build phases) phase by phase; every phase ran tests, ruff and mypy before committing. I kept a
private log of corrections while working; the real examples below come from it:

- **Rejected by me (the user):** after phases 0–4 I rejected the output's style and structure: a
  triple-quoted docstring on nearly every function, very long comments, too many small files (five
  repository modules, four schema modules, separate money/pricing modules, a service per resource),
  view dataclasses duplicating the Pydantic models, and a non-standard layout. I redirected it to a
  FastAPI-template layout (`backend/` + `frontend/`, `core/`, `api/routes/`, one `crud.py`, one
  `schemas.py`), a single `DomainError`, and short comments only where needed. Code went from
  3,379 to 1,889 lines with the same behaviour tested.
  Later the user asked for the folder-per-layer layout they use elsewhere (`db/`, `models/`,
  `schemas/`, `repositories/`), so the single files were split into one module per resource in each
  folder. The rest of that cleanup still applies: the same names in every layer, no docstrings, one
  `DomainError`.
- **Bug found by mutation testing:** breaking the service-level coupon check showed that a double
  redeem surfaced as a 500 from `orders.coupon_id UNIQUE`, because the order was inserted before
  the coupon was redeemed. The conditional UPDATE meant to guard I4 never ran. Fixed by redeeming
  first (deferred FK); the same mutation now gives a clean 409.
- **False confidence avoided:** a mutation-test loop printed nothing, which looked like "all
  guards verified". zsh had not split the test-file variable, so pytest never ran. Re-run
  under bash, it showed the expected failures.
- **Test that did not test what it claimed:** a report test's "failed checkout" actually succeeded.
  It was rewritten with a real stock-shortage failure and explicit expected totals.

## 10. What I would examine first with two more hours

1. Move payment out of the DB lock (authorise → commit → capture) and test a crash between
   charge and commit.
2. Admin authentication and rate limiting on checkout.
3. Idempotency-key TTL and abandoned-cart cleanup.
4. A Postgres port of `repositories/`, running the same concurrency tests against it.
5. Property-based tests for pricing (hypothesis) and a load test of concurrent checkouts.
