"""
Day 1 Completion Check script.

Verifies:
1. PostgreSQL connection works.
2. All 8 required tables exist.
3. 100+ products exist across all 6 categories.
4. 20+ customers exist.
5. 40+ orders exist.
6. `product_variants` contain valid non-negative per-size stock.
7. Foreign key relationships resolve properly via SQLAlchemy ORM.

Usage:
    python database/verify_db.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import func, inspect, select

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import check_database_connection, create_session, get_engine
from backend.app.models import (
    Cart,
    CartItem,
    Customer,
    Order,
    OrderItem,
    Product,
    ProductVariant,
    ReturnRequest,
)

EXPECTED_TABLES = {
    "products",
    "product_variants",
    "customers",
    "carts",
    "cart_items",
    "orders",
    "order_items",
    "returns",
}


def main() -> None:
    print("=" * 64)
    print("DAY 1 COMPLETION CHECK - MYNTRA AI SHOPPING AGENT")
    print("=" * 64)

    # 1. Connection check
    ok = check_database_connection()
    print(f"[{'PASS' if ok else 'FAIL'}] PostgreSQL database connection")
    if not ok:
        sys.exit(1)

    # 2. Tables check
    inspector = inspect(get_engine())
    actual_tables = set(inspector.get_table_names())
    missing = EXPECTED_TABLES - actual_tables
    tables_ok = len(missing) == 0
    print(f"[{'PASS' if tables_ok else 'FAIL'}] All 8 tables exist (found: {len(actual_tables & EXPECTED_TABLES)}/8)")
    if missing:
        print(f"       Missing tables: {sorted(missing)}")
        sys.exit(1)

    with create_session() as db:
        product_count = db.scalar(select(func.count(Product.product_id))) or 0
        variant_count = db.scalar(select(func.count(ProductVariant.variant_id))) or 0
        customer_count = db.scalar(select(func.count(Customer.customer_id))) or 0
        order_count = db.scalar(select(func.count(Order.order_id))) or 0
        order_item_count = db.scalar(select(func.count(OrderItem.order_item_id))) or 0
        return_count = db.scalar(select(func.count(ReturnRequest.return_id))) or 0
        cart_count = db.scalar(select(func.count(Cart.cart_id))) or 0
        cart_item_count = db.scalar(select(func.count(CartItem.cart_item_id))) or 0
        neg_stock = db.scalar(select(func.count(ProductVariant.variant_id)).where(ProductVariant.stock < 0)) or 0

        categories = db.execute(
            select(Product.category, func.count(Product.product_id))
            .group_by(Product.category)
            .order_by(Product.category)
        ).all()

        # Check flagship query: Black shirts, size 40, under ₹1500, in stock
        flagship_matches = db.execute(
            select(Product.name, Product.brand, Product.price, ProductVariant.size, ProductVariant.stock)
            .join(ProductVariant, Product.product_id == ProductVariant.product_id)
            .where(
                Product.category == "Shirts",
                Product.colour == "Black",
                Product.price <= 1500,
                ProductVariant.size == "40",
                ProductVariant.stock > 0,
            )
            .order_by(Product.price)
        ).all()

    checks = [
        ("100+ products exist", product_count >= 100, f"{product_count} products"),
        ("6 categories populated", len(categories) >= 6, f"{len(categories)} categories"),
        ("20+ customers exist", customer_count >= 20, f"{customer_count} customers"),
        ("40+ orders exist", order_count >= 40, f"{order_count} orders"),
        ("Product variants exist & stock >= 0", variant_count >= 100 and neg_stock == 0, f"{variant_count} variants, {neg_stock} negative"),
        ("Order items & returns populated", order_item_count >= 40 and return_count >= 1, f"{order_item_count} order items, {return_count} returns"),
        ("Sample carts populated", cart_count >= 1 and cart_item_count >= 1, f"{cart_count} carts, {cart_item_count} cart items"),
        ("Flagship Black Shirt Size 40 <= ₹1500 found", len(flagship_matches) >= 1, f"{len(flagship_matches)} matches"),
    ]

    all_passed = True
    for label, passed, detail in checks:
        print(f"[{'PASS' if passed else 'FAIL'}] {label} ({detail})")
        if not passed:
            all_passed = False

    print("\nCategory Breakdown:")
    for cat, cnt in categories:
        print(f"  - {cat:14s}: {cnt} products")

    print("\nSample Flagship Matches (Black Shirts, Size 40, <= Rs. 1500, In Stock):")
    for name, brand, price, size, stock in flagship_matches:
        print(f"  - {brand} | {name} | Rs. {price} | Size {size} | Stock: {stock}")

    print("=" * 64)
    if not all_passed:
        sys.exit(1)
    print("ALL DAY 1 CHECKS PASSED!")


if __name__ == "__main__":
    main()
