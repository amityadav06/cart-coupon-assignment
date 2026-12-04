# Decisions

The CRUD part of this assignment is simple. Most of my time went into making sure retries,
concurrent checkouts and failures can't leave the data in a bad state. This document explains
what I decided and why.

## 1. Invariants

These are the rules the system must never break. Each one is checked in the application (so the
client gets a clear error) and again in the database (so a bug can't corrupt data).

| # | Invariant | Where it's enforced | Tests |
|---|---|---|---|
| I1 | Never sell more stock than exists | `UPDATE products ... WHERE stock_quantity >= ?` in `repositories/product.py`, plus `CHECK (stock_quantity >= 0)` | `test_concurrency.py`, `test_checkout.py` |
| I2 | A cart becomes at most one order | cart status check in checkout, `close_cart ... WHERE status = 'OPEN'`, `orders.cart_id UNIQUE` | `test_concurrency.py` |
| I3 | A retried checkout returns the same order, no second charge | `idempotency_keys` row saved in the same transaction as the order | `test_checkout.py`, `test_concurrency.py` |
| I4 | A coupon is used at most once | `UPDATE coupons ... WHERE status = 'AVAILABLE'` and a rowcount check, `orders.coupon_id UNIQUE` | `test_concurrency.py`, `test_coupons.py` |
| I5 | A failed checkout changes nothing | the whole checkout is one transaction that rolls back on any error | `test_checkout.py`, `test_coupons.py` |
| I6 | One coupon per milestone | generation runs under the write lock, `coupons.milestone UNIQUE` | `test_coupons.py`, `test_concurrency.py` |
| I7 | Total is never negative and equals subtotal minus discount | discount capped at the subtotal in `pricing.py`, `CHECK` constraints on `orders` | `test_pricing.py`, `test_infrastructure.py` |
| I8 | An order still makes sense if product data changes later | `order_items` stores name, unit price, quantity and line total | `test_checkout.py` |
| I9 | Money is exact | integer cents everywhere, `STRICT` tables | `test_pricing.py` |
| I10 | The report doesn't change data and adds up | one read transaction over `orders`, `order_items` and `coupons` | `test_report.py` |

To check the tests actually protect these rules, I broke each guard on purpose (for example,
removed `AND stock_quantity >= ?`) and confirmed the tests failed.

## 2. Ambiguities and what I chose

- **Price changes after adding to cart:** the cart always shows the current price and flags lines
  where it changed. Checkout charges the current price. The client can send
  `expected_total_cents`; if the total doesn't match, checkout fails with 409 `PRICE_CHANGED`.
- **Stock changes after adding to cart:** adding checks stock but doesn't reserve it. Checkout
  checks again. If any item is short, nothing is bought and the error lists every short item.
- **Adding a product that's already in the cart** increases its quantity, and the new total
  quantity is checked against stock.
- **When a coupon becomes available:** milestone k is reached when successful orders >= k × n.
  The admin endpoint creates a coupon for the lowest reached milestone that doesn't have one yet.
  With n = 5 and 12 orders, two coupons can be generated and a third call returns 409.
- **Coupon rules:** coupons are created only by the admin, never automatically. A coupon is a
  random code anyone can use (not tied to a customer), works once, doesn't expire, and can't be
  combined with another. Its percentage is fixed when it's created. Orders that used a coupon
  still count towards the next milestone. Failed checkouts never count because they create no
  order.
- **Idempotency:** checkout requires an `Idempotency-Key`. Same key and same request returns the
  original order. Same key with a different request returns 422. Failed attempts aren't saved,
  so the client can fix the problem and retry with the same key.
- **100% coupon:** the total is 0 and the payment step is skipped.

## 3. Design decisions

## Decision: Lock early with `BEGIN IMMEDIATE`, plus conditional updates

**Context:** checkout does "check, then change" several times (is there stock? is the cart open?
is the coupon unused?). Two requests running at the same time could both pass the check.

**Options considered:** take SQLite's write lock at the start of every write (`BEGIN IMMEDIATE`);
optimistic locking with version columns and retries; `SELECT ... FOR UPDATE` (SQLite doesn't have
it).

**Choice:** `BEGIN IMMEDIATE` for every write, and every important change written as a conditional
`UPDATE ... WHERE` that I check the rowcount of.

**Why:** SQLite only allows one writer anyway, so taking the lock up front is simple and avoids
the case where SQLite fails a transaction that tries to upgrade from read to write. I tried a
normal `BEGIN` to compare: no data broke, but all six concurrency tests got "busy" errors. The
conditional updates and unique constraints still protect the data on their own.

**Consequences:** writes happen one at a time, which is fine at this scale. Reads aren't blocked
(WAL mode). If the lock wait passes 5 seconds the client gets 503 with `Retry-After`.

## Decision: Idempotency key stored in the same transaction as the order

**Context:** a client that times out doesn't know if its order went through, so it retries. The
retry must not create a second order or take stock twice.

**Options considered:** an `idempotency_keys` table written together with the order; caching
responses somewhere else (memory, Redis); relying only on the cart being checked out.

**Choice:** a table storing the key, a hash of the request and the order id, saved in the
checkout transaction.

**Why:** the key and the order are saved or rolled back together, so one can't exist without the
other. Using only the cart status can't tell a retry from a different request, and it would
return an error to a client whose first response was simply lost. A separate cache can get out of
sync with the database.

**Consequences:** the table keeps growing; it needs a cleanup job (not done). Keys are global
because there are no customer accounts.

## Decision: Charge the current price at checkout

**Context:** a price can change between adding to cart and checking out.

**Options considered:** keep the price from when the item was added; use the current price.

**Choice:** use the current price, show changes in the cart view, and let the client send
`expected_total_cents` to refuse a surprise.

**Why:** holding old prices in carts lets old carts get outdated deals and makes increases and
decreases behave differently. The expected total check gives the customer control without
having to reserve a price.

**Consequences:** the customer may pay a different amount than when they added the item, but they
can see it, and with `expected_total_cents` checkout stops instead of charging it.

## Decision: Don't reserve stock in carts

**Context:** stock can drop after something is added to a cart, and we must never oversell.

**Options considered:** reserve stock when adding (with an expiry); check only at checkout.

**Choice:** a soft check when adding, and the real check at checkout.

**Why:** reservations need expiry and cleanup, and abandoned carts would block real buyers. Never
overselling only needs the checkout check.

**Consequences:** two carts can both hold the last unit. Whoever checks out second gets 409
`INSUFFICIENT_STOCK`.

## Decision: Integer cents and one rounding step

**Context:** percentage discounts produce fractions of a cent, and floats give rounding errors.

**Options considered:** floats or `Decimal`; discount per line or on the whole cart; half-up or
banker's rounding.

**Choice:** integer cents everywhere, and the discount calculated once on the whole subtotal:
`(subtotal * percent + 50) // 100` (round half up), capped at the subtotal.

**Why:** integers are exact and easy to store. Rounding once means the result doesn't depend on
how the cart is split into lines. Half up is what people expect.

**Consequences:** the discount isn't split per line, so per-line refunds would need extra rules.

## Decision: Coupons generated by the admin, one per milestone

**Context:** the brief doesn't say who gets a coupon, whether it's created automatically, or how
to stop two admin calls from creating two coupons for the same milestone.

**Options considered:** create it automatically on the nth order or via an admin endpoint; tie it
to a customer or make it a shareable code; expiry or none.

**Choice:** an admin endpoint that creates a random code for the lowest milestone without a
coupon. No expiry.

**Why:** it matches the brief and keeps checkout simpler. Storing the milestone number with a
unique constraint makes "one coupon per milestone" a database rule. Counting happens under the
write lock, so two calls at once can't both claim the same milestone.

**Consequences:** a code can be shared with anyone. If n is changed later, which milestones count
as reached changes too.

## Decision: Don't save failed attempts for idempotency

**Context:** a checkout can fail for reasons the client can fix (stock, payment, price). Should a
retry with the same key repeat the failure?

**Options considered:** save only successful results; save failures too and replay them; save
failures for a short time.

**Choice:** only successful checkouts are saved.

**Why:** a client that got "out of stock" or "payment failed" should be able to retry with the
same key once the problem is fixed. Replaying failures would force a new key, which loses the
retry protection.

**Consequences:** retrying a failed request can give a different result. That's intended.

## Decision: Fake payment gateway called inside the transaction

**Context:** no real payment is needed, but a failed payment must leave stock, coupon and cart
untouched, and it should be clear where a real provider would go.

**Options considered:** call the gateway inside the database transaction; authorise outside it
and capture after commit.

**Choice:** a small `PaymentGateway` interface with a fake that always succeeds, called inside the
transaction. Tests swap in one that declines or crashes.

**Why:** with a fake it gives exact all-or-nothing behaviour and is easy to test.

**Consequences:** with a real provider this would hold the lock during a network call, and a
crash after charging but before commit would charge without an order. In production I would
authorise first (passing the idempotency key to the provider), save the order, then capture, and
void the authorisation if saving fails.

## 4. Transaction and concurrency strategy

Checkout runs as one transaction, in this order:

1. Look up the idempotency key. Same request: return the saved order. Different request: 422.
2. Load the cart. It must exist, be open and not be empty.
3. Check the coupon exists and is still available.
4. Take stock for each line with a conditional update, in product id order. Collect every
   shortage and fail once with all of them.
5. Calculate the total and compare it with `expected_total_cents` if given.
6. Charge the payment gateway (skipped when the total is 0).
7. Mark the coupon used (conditional update), save the order and its items, close the cart
   (conditional update), save the idempotency key.
8. Commit. If anything fails, everything rolls back.

The coupon is marked used before the order row is saved. I did it in the other order first, and
a race then showed up as a 500 from a unique constraint instead of a clean 409.

Cart edits use the same kind of transaction and check the cart is still open, so an edit and a
checkout of the same cart can't overlap. The report runs in a single read transaction, so all its
numbers come from the same snapshot.

The concurrency tests use a real database file, a separate connection per request, and a barrier
so all threads start at the same moment.

## 5. Money and rounding

All amounts are integer cents in the API, the database and the code. The only rounding happens in
`pricing.py`: discount = `(subtotal * percent + 50) // 100`, capped at the subtotal. Line total is
unit price × quantity. The frontend only formats cents for display.

## 6. Errors

Every error has the same JSON shape: `code`, `message`, `details` and `request_id`. Clients use
`code`; `details` has the useful data (for example every short item for `INSUFFICIENT_STOCK`).

- 400: missing or bad header
- 402: payment failed
- 404: not found
- 409: conflict with the current state (retrying the same request won't help)
- 422: invalid input
- 503: database busy, safe to retry (`Retry-After` is set)

Unexpected errors return a generic 500. The stack trace only goes to the log, never to the
client. Every response has an `X-Request-ID` that also appears in the logs.

## 7. Done vs deferred

**Done:** everything the brief asks for, plus idempotent checkout, the price-change guard,
503 handling when the database is busy, request ids in logs, and a small frontend.

**Deferred:** admin auth, coupon expiry, cleanup of old idempotency keys and abandoned carts,
pagination, rate limiting, a real payment provider, an outbox for events, and schema migrations.

## 8. Running on multiple instances

SQLite is fine for one instance. For several instances and more traffic I would:

- Move to Postgres. The same conditional `UPDATE ... WHERE` statements are still atomic per row,
  so I1, I2 and I4 hold. Lock the cart row with `SELECT ... FOR UPDATE`, and lock products in id
  order to avoid deadlocks.
- Keep unique constraints as the final safety net (cart id on orders, coupon milestone,
  idempotency key). If two instances insert the same idempotency key, the loser returns the
  winner's order.
- Add a TTL to idempotency keys, possibly scoped per customer.
- Use authorise, then commit, then capture for payments.
- Use an outbox table for events like "order placed".
- Keep a counter row for successful orders instead of `COUNT(*)` when checking milestones.
- Run reports on a read replica or pre-computed tables.
- Add auth on `/admin` and rate limiting on checkout.

## 9. How I used AI

I used Claude Code to write most of the code. I wrote a spec first (the invariants, the rules
above and the build order) and had it build one phase at a time. I reviewed each phase, and tests,
ruff and mypy had to pass before I committed. Some places where I corrected or redirected it:

- **I rejected its first version of the code.** Nearly every function had a docstring, comments
  were long, and there were too many small files and duplicate data classes. I had it simplify:
  short comments only where needed, one error class instead of many, and a standard FastAPI
  layout. Later I asked for the `db/`, `models/`, `schemas/`, `repositories/` folder layout I'm
  used to.
- **Breaking guards on purpose found a real bug.** My spec required breaking each guard to prove
  the tests catch it. With the coupon availability check removed, a double redeem came back as a
  500 instead of a 409. The generated code saved the order before marking the coupon used, so a
  unique constraint failed first and the intended check never ran. The order was swapped (with a
  deferred foreign key) and the same experiment now gives a clean 409.
- **A green result that meant nothing.** The first run of that guard-breaking script printed no
  failures, which looked like success. Nothing had actually run, because zsh doesn't split
  variables the way bash does. Re-run in bash, it showed the expected failures. This is why I
  only trust a test after seeing it fail.
- **A test that didn't test what it said.** The first report test was meant to include a failed
  checkout, but that checkout actually succeeded. It was rewritten with a real stock failure and
  fixed expected numbers instead of numbers recomputed from the same database.

## 10. With two more hours

1. Move payment out of the database lock (authorise, commit, capture) and test a crash between
   charging and committing.
2. Add admin auth and rate limiting on checkout.
3. Add cleanup for old idempotency keys and abandoned carts.
4. Port the repositories to Postgres and run the same concurrency tests against it.
