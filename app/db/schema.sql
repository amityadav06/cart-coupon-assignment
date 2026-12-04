-- Schema for the checkout service.
--
-- Constraints here are the last line of defence: application code gives friendly
-- errors, these guarantee correctness even if the application has a bug.
-- STRICT tables (SQLite >= 3.37) reject values of the wrong type, so a float can
-- never be stored in a money column (I9).
-- Statements are idempotent (IF NOT EXISTS) so startup can run this every time.

CREATE TABLE IF NOT EXISTS products (
    id               TEXT    NOT NULL PRIMARY KEY,
    name             TEXT    NOT NULL,
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents > 0),
    stock_quantity   INTEGER NOT NULL CHECK (stock_quantity >= 0)          -- I1
) STRICT;

CREATE TABLE IF NOT EXISTS carts (
    id         TEXT NOT NULL PRIMARY KEY,
    status     TEXT NOT NULL CHECK (status IN ('OPEN', 'CHECKED_OUT')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS cart_items (
    cart_id                 TEXT    NOT NULL REFERENCES carts (id),
    product_id              TEXT    NOT NULL REFERENCES products (id),
    quantity                INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_at_add_cents INTEGER NOT NULL CHECK (unit_price_at_add_cents > 0),
    PRIMARY KEY (cart_id, product_id)
) STRICT;

CREATE TABLE IF NOT EXISTS orders (
    id                     TEXT    NOT NULL PRIMARY KEY,
    order_number           INTEGER NOT NULL UNIQUE,          -- 1,2,3... successful orders only
    cart_id                TEXT    NOT NULL UNIQUE REFERENCES carts (id),   -- I2
    subtotal_cents         INTEGER NOT NULL CHECK (subtotal_cents >= 0),
    discount_cents         INTEGER NOT NULL CHECK (discount_cents >= 0),
    total_cents            INTEGER NOT NULL CHECK (total_cents >= 0),    -- I7
    coupon_id              TEXT    NULL UNIQUE REFERENCES coupons (id),  -- I4 backstop
    coupon_percent_applied INTEGER NULL CHECK (coupon_percent_applied BETWEEN 1 AND 100),
    created_at             TEXT    NOT NULL,
    CHECK (total_cents = subtotal_cents - discount_cents),               -- I7
    CHECK ((coupon_id IS NULL) = (coupon_percent_applied IS NULL))
) STRICT;

-- I8: each line snapshots what was charged, so the order explains itself forever.
CREATE TABLE IF NOT EXISTS order_items (
    order_id         TEXT    NOT NULL REFERENCES orders (id),
    product_id       TEXT    NOT NULL,
    product_name     TEXT    NOT NULL,
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents > 0),
    quantity         INTEGER NOT NULL CHECK (quantity > 0),
    line_total_cents INTEGER NOT NULL,
    PRIMARY KEY (order_id, product_id),
    CHECK (line_total_cents = unit_price_cents * quantity)
) STRICT;

CREATE TABLE IF NOT EXISTS coupons (
    id                TEXT    NOT NULL PRIMARY KEY,
    code              TEXT    NOT NULL UNIQUE,
    milestone         INTEGER NOT NULL UNIQUE CHECK (milestone >= 1),    -- I6
    discount_percent  INTEGER NOT NULL CHECK (discount_percent BETWEEN 1 AND 100),
    status            TEXT    NOT NULL CHECK (status IN ('AVAILABLE', 'REDEEMED')),
    created_at        TEXT    NOT NULL,
    redeemed_at       TEXT    NULL,
    redeemed_order_id TEXT    NULL UNIQUE REFERENCES orders (id),        -- I4 backstop
    -- Redemption fields are set if and only if the coupon is REDEEMED.
    CHECK (
        (status = 'AVAILABLE' AND redeemed_at IS NULL AND redeemed_order_id IS NULL)
        OR (status = 'REDEEMED' AND redeemed_at IS NOT NULL AND redeemed_order_id IS NOT NULL)
    )
) STRICT;

-- I3: only successful checkouts are recorded; a retry with the same key replays the order.
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key          TEXT NOT NULL PRIMARY KEY,
    request_hash TEXT NOT NULL,
    order_id     TEXT NOT NULL REFERENCES orders (id),
    created_at   TEXT NOT NULL
) STRICT;

CREATE INDEX IF NOT EXISTS idx_order_items_product ON order_items (product_id);
