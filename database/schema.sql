-- =============================================================================
-- Myntra AI Shopping Agent - Day 1 PostgreSQL Database Schema
-- =============================================================================
-- This SQL file mirrors the SQLAlchemy ORM models in `backend/app/models/`.
-- You can run it directly in psql or the Supabase SQL Editor, OR run:
--     python database/init_db.py
-- =============================================================================

-- 1. PRODUCTS
CREATE TABLE IF NOT EXISTS products (
    product_id  SERIAL PRIMARY KEY,
    name        VARCHAR(200) NOT NULL,
    brand       VARCHAR(100) NOT NULL,
    category    VARCHAR(50)  NOT NULL,
    price       NUMERIC(10, 2) NOT NULL,
    colour      VARCHAR(50)  NOT NULL,
    description TEXT         NOT NULL,
    image_url   VARCHAR(500),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_products_price_positive CHECK (price > 0),
    CONSTRAINT ck_products_valid_category CHECK (
        category IN ('Shirts', 'T-Shirts', 'Jeans', 'Shoes', 'Dresses', 'Accessories')
    )
);

CREATE INDEX IF NOT EXISTS idx_products_category ON products (category);
CREATE INDEX IF NOT EXISTS idx_products_colour ON products (colour);
CREATE INDEX IF NOT EXISTS idx_products_brand ON products (brand);
CREATE INDEX IF NOT EXISTS idx_products_price ON products (price);
CREATE INDEX IF NOT EXISTS idx_products_category_colour_price ON products (category, colour, price);

-- 2. PRODUCT VARIANTS (Per-size stock management)
CREATE TABLE IF NOT EXISTS product_variants (
    variant_id  SERIAL PRIMARY KEY,
    product_id  INTEGER     NOT NULL REFERENCES products (product_id) ON DELETE CASCADE,
    size        VARCHAR(20) NOT NULL,
    stock       INTEGER     NOT NULL DEFAULT 0,

    CONSTRAINT uq_product_variants_product_size UNIQUE (product_id, size),
    CONSTRAINT ck_product_variants_stock_non_negative CHECK (stock >= 0)
);

CREATE INDEX IF NOT EXISTS idx_product_variants_product_id ON product_variants (product_id);
CREATE INDEX IF NOT EXISTS idx_product_variants_size ON product_variants (size);

-- 3. CUSTOMERS
CREATE TABLE IF NOT EXISTS customers (
    customer_id      SERIAL PRIMARY KEY,
    name             VARCHAR(120) NOT NULL,
    email            VARCHAR(255) NOT NULL UNIQUE,
    phone            VARCHAR(20)  NOT NULL,
    city             VARCHAR(100) NOT NULL,
    delivery_address TEXT         NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_customers_city ON customers (city);

-- 4. CARTS (One active cart per customer)
CREATE TABLE IF NOT EXISTS carts (
    cart_id     SERIAL PRIMARY KEY,
    customer_id INTEGER     NOT NULL UNIQUE REFERENCES customers (customer_id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. CART ITEMS
CREATE TABLE IF NOT EXISTS cart_items (
    cart_item_id SERIAL PRIMARY KEY,
    cart_id      INTEGER     NOT NULL REFERENCES carts (cart_id) ON DELETE CASCADE,
    product_id   INTEGER     NOT NULL REFERENCES products (product_id) ON DELETE CASCADE,
    size         VARCHAR(20) NOT NULL,
    quantity     INTEGER     NOT NULL,

    CONSTRAINT uq_cart_items_cart_product_size UNIQUE (cart_id, product_id, size),
    CONSTRAINT ck_cart_items_quantity_positive CHECK (quantity > 0)
);

CREATE INDEX IF NOT EXISTS idx_cart_items_cart_id ON cart_items (cart_id);
CREATE INDEX IF NOT EXISTS idx_cart_items_product_id ON cart_items (product_id);

-- 6. ORDERS
CREATE TABLE IF NOT EXISTS orders (
    order_id         SERIAL PRIMARY KEY,
    customer_id      INTEGER        NOT NULL REFERENCES customers (customer_id) ON DELETE RESTRICT,
    status           VARCHAR(30)    NOT NULL DEFAULT 'PLACED',
    total            NUMERIC(10, 2) NOT NULL,
    delivery_address TEXT           NOT NULL,
    created_at       TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    delivered_at     TIMESTAMPTZ,

    CONSTRAINT ck_orders_total_non_negative CHECK (total >= 0),
    CONSTRAINT ck_orders_valid_status CHECK (
        status IN ('PLACED', 'CONFIRMED', 'SHIPPED', 'DELIVERED', 'CANCELLED', 'RETURNED')
    ),
    CONSTRAINT ck_orders_delivered_after_created CHECK (
        delivered_at IS NULL OR delivered_at >= created_at
    )
);

CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON orders (customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders (status);
CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders (created_at);

-- 7. ORDER ITEMS
CREATE TABLE IF NOT EXISTS order_items (
    order_item_id SERIAL PRIMARY KEY,
    order_id      INTEGER        NOT NULL REFERENCES orders (order_id) ON DELETE CASCADE,
    product_id    INTEGER        NOT NULL REFERENCES products (product_id) ON DELETE RESTRICT,
    size          VARCHAR(20)    NOT NULL,
    quantity      INTEGER        NOT NULL,
    price         NUMERIC(10, 2) NOT NULL,

    CONSTRAINT ck_order_items_quantity_positive CHECK (quantity > 0),
    CONSTRAINT ck_order_items_price_positive CHECK (price > 0)
);

CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items (order_id);
CREATE INDEX IF NOT EXISTS idx_order_items_product_id ON order_items (product_id);

-- 8. RETURNS (At most one return per order)
CREATE TABLE IF NOT EXISTS returns (
    return_id  SERIAL PRIMARY KEY,
    order_id   INTEGER     NOT NULL UNIQUE REFERENCES orders (order_id) ON DELETE RESTRICT,
    reason     TEXT        NOT NULL,
    status     VARCHAR(30) NOT NULL DEFAULT 'REQUESTED',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_returns_valid_status CHECK (
        status IN ('REQUESTED', 'APPROVED', 'PICKED_UP', 'REFUNDED', 'REJECTED')
    )
);

CREATE INDEX IF NOT EXISTS idx_returns_status ON returns (status);

-- 9. PENDING CHECKOUTS (Day 2: Backend-enforced explicit customer confirmation)
CREATE TABLE IF NOT EXISTS pending_checkouts (
    checkout_id           SERIAL PRIMARY KEY,
    customer_id           INTEGER        NOT NULL UNIQUE REFERENCES customers (customer_id) ON DELETE CASCADE,
    confirmation_token    VARCHAR(64)    NOT NULL UNIQUE,
    cart_snapshot_hash    VARCHAR(64)    NOT NULL,
    expected_total        NUMERIC(10, 2) NOT NULL,
    status                VARCHAR(20)    NOT NULL DEFAULT 'PENDING',
    customer_confirmed_at TIMESTAMPTZ,
    created_at            TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    expires_at            TIMESTAMPTZ    NOT NULL,

    CONSTRAINT ck_pending_checkouts_total_non_negative CHECK (expected_total >= 0),
    CONSTRAINT ck_pending_checkouts_valid_status CHECK (
        status IN ('PENDING', 'CONFIRMED', 'COMPLETED', 'CANCELLED', 'EXPIRED')
    )
);

CREATE INDEX IF NOT EXISTS idx_pending_checkouts_status ON pending_checkouts (status);
