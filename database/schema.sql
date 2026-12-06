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

-- 3. CUSTOMERS (Unified CUSTOMER / ADMIN accounts with bcrypt password hashes)
CREATE TABLE IF NOT EXISTS customers (
    customer_id      SERIAL PRIMARY KEY,
    name             VARCHAR(120) NOT NULL,
    email            VARCHAR(255) NOT NULL UNIQUE,
    phone            VARCHAR(20)  NOT NULL,
    city             VARCHAR(100) NOT NULL DEFAULT 'Bengaluru',
    delivery_address TEXT         NOT NULL DEFAULT '',
    password_hash    VARCHAR(255),
    role             VARCHAR(20)  NOT NULL DEFAULT 'CUSTOMER',
    is_active        BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_customers_valid_role CHECK (role IN ('CUSTOMER', 'ADMIN'))
);

CREATE INDEX IF NOT EXISTS idx_customers_city ON customers (city);
CREATE INDEX IF NOT EXISTS idx_customers_role ON customers (role);

-- 3B. ADMIN INVITATION CODES (Phase 2: Hashed, revocable codes for Admin Register)
CREATE TABLE IF NOT EXISTS admin_invitation_codes (
    invite_id     SERIAL PRIMARY KEY,
    code_hash     VARCHAR(128) NOT NULL UNIQUE,
    code_prefix   VARCHAR(20)  NOT NULL,
    label         VARCHAR(120) NOT NULL DEFAULT 'Admin Invitation',
    created_by_id INTEGER      REFERENCES customers (customer_id) ON DELETE SET NULL,
    max_uses      INTEGER      NOT NULL DEFAULT 1,
    uses_count    INTEGER      NOT NULL DEFAULT 0,
    expires_at    TIMESTAMPTZ,
    revoked_at    TIMESTAMPTZ,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_admin_invites_max_uses_positive CHECK (max_uses >= 1),
    CONSTRAINT ck_admin_invites_uses_bounds CHECK (uses_count >= 0 AND uses_count <= max_uses)
);

CREATE INDEX IF NOT EXISTS idx_admin_invites_code_hash ON admin_invitation_codes (code_hash);

-- 3C. AUTH SESSIONS (Phase 2: Server-side JWT session tracking & logout revocation)
CREATE TABLE IF NOT EXISTS auth_sessions (
    session_id SERIAL PRIMARY KEY,
    jti        VARCHAR(64) NOT NULL UNIQUE,
    user_id    INTEGER     NOT NULL REFERENCES customers (customer_id) ON DELETE CASCADE,
    role       VARCHAR(20) NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_auth_sessions_valid_role CHECK (role IN ('CUSTOMER', 'ADMIN'))
);

CREATE INDEX IF NOT EXISTS idx_auth_sessions_jti ON auth_sessions (jti);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_user_id ON auth_sessions (user_id);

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

-- 10. EMAIL NOTIFICATIONS (Day 5 + Phase 3: Multi-customer outbound email audit log)
CREATE TABLE IF NOT EXISTS email_notifications (
    notification_id     SERIAL PRIMARY KEY,
    customer_id         INTEGER      NOT NULL REFERENCES customers (customer_id) ON DELETE CASCADE,
    order_id            INTEGER      REFERENCES orders (order_id) ON DELETE SET NULL,
    event_type          VARCHAR(40)  NOT NULL,
    recipient_email     VARCHAR(255) NOT NULL,
    subject             VARCHAR(255) NOT NULL,
    body                TEXT         NOT NULL,
    html_body           TEXT,
    delivery_status     VARCHAR(20)  NOT NULL DEFAULT 'PENDING',
    provider            VARCHAR(20)  NOT NULL DEFAULT 'log',
    provider_message_id VARCHAR(160),
    reply_to_address    VARCHAR(255),
    correlation_tag     VARCHAR(80),
    is_simulated        BOOLEAN      NOT NULL DEFAULT TRUE,
    error_message       TEXT,
    retry_count         INTEGER      NOT NULL DEFAULT 0,
    idempotency_key     VARCHAR(120) UNIQUE,
    sent_at             TIMESTAMPTZ,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_email_notifications_valid_event CHECK (
        event_type IN (
            'ORDER_CONFIRMATION', 'ORDER_CANCELLED', 'SHIPPING_UPDATE', 'DELIVERY_UPDATE',
            'RETURN_REASON_PROMPT', 'RETURN_CONFIRMATION', 'RETURN_REJECTED', 'SUPPORT_HANDOFF'
        )
    ),
    CONSTRAINT ck_email_notifications_valid_status CHECK (
        delivery_status IN ('PENDING', 'LOGGED', 'SENT', 'FAILED')
    ),
    CONSTRAINT ck_email_notifications_valid_provider CHECK (
        provider IN ('log', 'smtp', 'resend')
    )
);

CREATE INDEX IF NOT EXISTS idx_email_notifications_customer_id ON email_notifications (customer_id);
CREATE INDEX IF NOT EXISTS idx_email_notifications_order_id ON email_notifications (order_id);
CREATE INDEX IF NOT EXISTS idx_email_notifications_event_type ON email_notifications (event_type);
CREATE INDEX IF NOT EXISTS idx_email_notifications_delivery_status ON email_notifications (delivery_status);

-- 11. CHAT LOGS (Day 6: Admin AI chat monitoring & analytics)
CREATE TABLE IF NOT EXISTS chat_logs (
    log_id             SERIAL PRIMARY KEY,
    customer_id        INTEGER      NOT NULL REFERENCES customers (customer_id) ON DELETE CASCADE,
    session_id         VARCHAR(100) NOT NULL,
    user_message       TEXT         NOT NULL,
    ai_reply           TEXT         NOT NULL,
    tools_called       VARCHAR(500) NOT NULL DEFAULT '',
    escalated_to_human BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_logs_customer_id ON chat_logs (customer_id);
CREATE INDEX IF NOT EXISTS idx_chat_logs_session_id ON chat_logs (session_id);
CREATE INDEX IF NOT EXISTS idx_chat_logs_created_at ON chat_logs (created_at);

-- 12. SUPPORT TICKETS (Day 6 + Phase 5: Human support handoff queue with conversation summary)
CREATE TABLE IF NOT EXISTS support_tickets (
    ticket_id            SERIAL PRIMARY KEY,
    customer_id          INTEGER      NOT NULL REFERENCES customers (customer_id) ON DELETE CASCADE,
    order_id             INTEGER      REFERENCES orders (order_id) ON DELETE SET NULL,
    session_id           VARCHAR(100),
    issue_summary        TEXT         NOT NULL,
    conversation_summary TEXT,
    escalated_reason     VARCHAR(40)  NOT NULL DEFAULT 'CUSTOMER_REQUEST',
    priority             VARCHAR(20)  NOT NULL DEFAULT 'MEDIUM',
    status               VARCHAR(20)  NOT NULL DEFAULT 'OPEN',
    assigned_agent       VARCHAR(120),
    resolution_notes     TEXT,
    created_at           TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_support_tickets_valid_priority CHECK (priority IN ('LOW', 'MEDIUM', 'HIGH')),
    CONSTRAINT ck_support_tickets_valid_status CHECK (status IN ('OPEN', 'IN_PROGRESS', 'RESOLVED')),
    CONSTRAINT ck_support_tickets_valid_reason CHECK (
        escalated_reason IN ('CUSTOMER_REQUEST', 'AI_UNRESOLVED', 'MANUAL_BUTTON')
    )
);

CREATE INDEX IF NOT EXISTS idx_support_tickets_status ON support_tickets (status);
CREATE INDEX IF NOT EXISTS idx_support_tickets_customer_id ON support_tickets (customer_id);
CREATE INDEX IF NOT EXISTS idx_support_tickets_session_id ON support_tickets (session_id);

-- 15. CHAT SESSIONS (Phase 5: Persistent conversation sessions for AI & Human Support)
CREATE TABLE IF NOT EXISTS chat_sessions (
    session_id  VARCHAR(100) PRIMARY KEY,
    customer_id INTEGER      NOT NULL REFERENCES customers (customer_id) ON DELETE CASCADE,
    status      VARCHAR(20)  NOT NULL DEFAULT 'ACTIVE',
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_chat_sessions_valid_status CHECK (status IN ('ACTIVE', 'ESCALATED', 'RESOLVED'))
);

CREATE INDEX IF NOT EXISTS idx_chat_sessions_customer_id ON chat_sessions (customer_id);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_updated_at ON chat_sessions (updated_at);

-- 16. CHAT MESSAGES (Phase 5: Persistent CUSTOMER, AI, and HUMAN_AGENT messages)
CREATE TABLE IF NOT EXISTS chat_messages (
    message_id   SERIAL PRIMARY KEY,
    session_id   VARCHAR(100) NOT NULL REFERENCES chat_sessions (session_id) ON DELETE CASCADE,
    customer_id  INTEGER      NOT NULL REFERENCES customers (customer_id) ON DELETE CASCADE,
    ticket_id    INTEGER      REFERENCES support_tickets (ticket_id) ON DELETE SET NULL,
    sender_role  VARCHAR(20)  NOT NULL,
    sender_name  VARCHAR(120),
    message_text TEXT         NOT NULL,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_chat_messages_valid_sender_role CHECK (sender_role IN ('CUSTOMER', 'AI', 'HUMAN_AGENT'))
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_session_id ON chat_messages (session_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_customer_id ON chat_messages (customer_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_ticket_id ON chat_messages (ticket_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_created_at ON chat_messages (created_at);

-- 17. INBOUND EMAIL EVENTS (Phase 4: Duplicate webhook / IMAP event protection)
CREATE TABLE IF NOT EXISTS inbound_email_events (
    event_id          SERIAL PRIMARY KEY,
    provider_event_id VARCHAR(160) NOT NULL UNIQUE,
    source            VARCHAR(20)  NOT NULL DEFAULT 'webhook',
    sender_email      VARCHAR(255) NOT NULL,
    to_address        VARCHAR(255),
    subject           VARCHAR(500) NOT NULL,
    body              TEXT         NOT NULL,
    correlation_tag   VARCHAR(80),
    order_id          INTEGER      REFERENCES orders (order_id) ON DELETE SET NULL,
    processing_status VARCHAR(30)  NOT NULL DEFAULT 'PROCESSED',
    received_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_inbound_email_events_sender ON inbound_email_events (sender_email);
CREATE INDEX IF NOT EXISTS idx_inbound_email_events_order_id ON inbound_email_events (order_id);

-- 18. EMAIL RETURN CONVERSATIONS (Phase 4: Two-step RETURN -> ask reason -> confirm state machine)
CREATE TABLE IF NOT EXISTS email_return_conversations (
    conversation_id SERIAL PRIMARY KEY,
    customer_id     INTEGER     NOT NULL REFERENCES customers (customer_id) ON DELETE CASCADE,
    order_id        INTEGER     NOT NULL REFERENCES orders (order_id) ON DELETE CASCADE,
    correlation_tag VARCHAR(80) NOT NULL,
    state           VARCHAR(30) NOT NULL DEFAULT 'AWAITING_REASON',
    return_id       INTEGER     REFERENCES returns (return_id) ON DELETE SET NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_email_return_conv_valid_state CHECK (
        state IN ('AWAITING_REASON', 'COMPLETED', 'REJECTED', 'EXPIRED')
    )
);

CREATE INDEX IF NOT EXISTS idx_email_return_conv_customer_order ON email_return_conversations (customer_id, order_id);
CREATE INDEX IF NOT EXISTS idx_email_return_conv_state ON email_return_conversations (state);

-- 19. TOOL EXECUTION LOGS (Phase 6: Detailed PII-masked JSON input/output audit log)
CREATE TABLE IF NOT EXISTS tool_execution_logs (
    exec_id          SERIAL PRIMARY KEY,
    customer_id      INTEGER      NOT NULL REFERENCES customers (customer_id) ON DELETE CASCADE,
    session_id       VARCHAR(100),
    tool_name        VARCHAR(80)  NOT NULL,
    tool_input_json  TEXT         NOT NULL DEFAULT '{}',
    tool_output_json TEXT         NOT NULL DEFAULT '{}',
    execution_status VARCHAR(20)  NOT NULL DEFAULT 'SUCCESS',
    duration_ms      INTEGER      NOT NULL DEFAULT 0,
    executed_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_tool_execution_logs_valid_status CHECK (execution_status IN ('SUCCESS', 'ERROR'))
);

CREATE INDEX IF NOT EXISTS idx_tool_exec_logs_customer_id ON tool_execution_logs (customer_id);
CREATE INDEX IF NOT EXISTS idx_tool_exec_logs_tool_name ON tool_execution_logs (tool_name);
CREATE INDEX IF NOT EXISTS idx_tool_exec_logs_executed_at ON tool_execution_logs (executed_at);

-- 20. AI USAGE LOGS (Phase 6: Actual Gemini token usage & calculated USD cost per day)
CREATE TABLE IF NOT EXISTS ai_usage_logs (
    usage_id           SERIAL PRIMARY KEY,
    customer_id        INTEGER        NOT NULL REFERENCES customers (customer_id) ON DELETE CASCADE,
    session_id         VARCHAR(100),
    model_name         VARCHAR(80)    NOT NULL,
    prompt_tokens      INTEGER        NOT NULL DEFAULT 0,
    completion_tokens  INTEGER        NOT NULL DEFAULT 0,
    total_tokens       INTEGER        NOT NULL DEFAULT 0,
    estimated_cost_usd NUMERIC(12, 8) NOT NULL DEFAULT 0,
    created_at         TIMESTAMPTZ    NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_usage_logs_customer_id ON ai_usage_logs (customer_id);
CREATE INDEX IF NOT EXISTS idx_ai_usage_logs_created_at ON ai_usage_logs (created_at);
