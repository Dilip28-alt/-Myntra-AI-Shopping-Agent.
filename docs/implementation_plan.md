# Implementation Plan — Phase 1 (Day 1 to Day 3)

This document maps out the step-by-step architecture for **Myntra AI Shopping Agent (Phase 1)**. Each day is built, verified, and tested before moving to the next.

---

## Day 1: PostgreSQL Database Architecture & Seed Data (Completed)

### Objectives
1. Design and create the 8 core PostgreSQL tables (`products`, `product_variants`, `customers`, `carts`, `cart_items`, `orders`, `order_items`, `returns`).
2. Enforce data integrity at the database level:
   - Primary keys, foreign keys with appropriate `ON DELETE` rules.
   - `UNIQUE (product_id, size)` on `product_variants`.
   - `UNIQUE (customer_id)` on `carts`.
   - `UNIQUE (cart_id, product_id, size)` on `cart_items`.
   - `UNIQUE (order_id)` on `returns` (prevents duplicate returns).
   - `CHECK (stock >= 0)`, `CHECK (price > 0)`, `CHECK (quantity > 0)`, valid category & status enums.
   - Strategic indexes for fast search by category, colour, brand, price, and size.
3. Build clean, beginner-friendly SQLAlchemy 2.0 ORM models (`backend/app/models/`) and connection management (`backend/app/config.py`, `backend/app/database.py`).
4. Write an idempotent seed script (`database/seed.py`) populating:
   - **108 products** across all 6 categories (`Shirts`, `T-Shirts`, `Jeans`, `Shoes`, `Dresses`, `Accessories`), multiple well-known brands, varied prices and colours (including multiple black formal shirts under ₹1500 in size 40 for testing the flagship scenario!).
   - **450+ size variants** with varied stock counts (including `stock = 0` out-of-stock variants and `stock = 1` last-piece variants to test concurrency in Day 2).
   - **25 customers** across major Indian cities.
   - **48 orders** covering all statuses (`PLACED`, `CONFIRMED`, `SHIPPED`, `DELIVERED`, `CANCELLED`, `RETURNED`), including delivered orders within 15 days and delivered orders older than 15 days (for Day 2 return window testing).
   - **Sample order items** and **6 return records**.
5. Verify with `database/verify_db.py` and automated Pytest suite (`tests/test_day1_database.py`).

---

## Day 2: Modular FastAPI Backend & 8 Shopping Tools (Completed)

### Objectives
1. Implement repository, service, tool, schema, and API layers under `backend/app/`.
2. Add authenticated customer dependency (development header/session auth clearly documented, never trusting AI-supplied `customer_id`).
3. Implement all 8 reusable backend tools:
   - `search_products`, `get_product`, `add_to_cart`, `view_cart`, `place_order`, `track_order`, `start_return`, `get_my_orders`.
4. Implement **Pending Checkout Confirmation** state (`pending_checkouts` table) on the backend so `place_order` cannot run without an explicit backend-verified customer confirmation action.
5. Use PostgreSQL row-level locking (`SELECT ... FOR UPDATE` with `populate_existing=True`) PLUS atomic conditional SQL (`UPDATE product_variants SET stock = stock - qty WHERE stock >= qty RETURNING stock`) inside transactions to eliminate race conditions when two customers try to buy the last unit.
6. Verify every tool and business rule with Pytest before starting Day 3.

---

## Day 3: Gemini AI Agent & Myntra-Inspired React UI (Completed)

### Objectives
1. Integrate Google Gemini (`gemini-3.5-flash-lite` via `google-genai` SDK) with function/tool calling bound to the 8 Day 2 backend tools.
2. Add per-customer multi-turn conversational memory (`ConversationMemoryStore`) and strict system guardrails (never invent products/prices/stock, refuse unauthorized discounts, ask only for missing required info, trigger backend-verified pending checkout confirmation flow).
3. Build a Myntra-inspired React + Vite + Tailwind CSS frontend with chat panel, product cards, live per-size stock selector, product detail modal, add-to-bag, shopping bag sidebar, explicit order confirmation card, and orders panel.
4. Run full Pytest suite (covering all 14+ required test cases) and Vite production build verification.
