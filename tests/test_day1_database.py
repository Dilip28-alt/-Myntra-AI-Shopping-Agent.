"""
Day 1 Automated Database Tests (Pytest).

Verifies:
1. PostgreSQL database connection works.
2. All 8 required tables are created.
3. Seeded catalog has 100+ products across all 6 categories and multiple brands.
4. 20+ customers and 40+ orders exist with consistent order totals & returns.
5. `product_variants` track per-size stock separately with no negative stock.
6. Foreign key relationships work via SQLAlchemy ORM.
7. PostgreSQL constraints reject negative stock, duplicate sizes, invalid FKs,
   and duplicate returns for the same order.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.database import check_database_connection, get_engine
from backend.app.models import (
    VALID_CATEGORIES,
    Cart,
    CartItem,
    Customer,
    Order,
    OrderItem,
    Product,
    ProductVariant,
    ReturnRequest,
)


def test_database_connection_works() -> None:
    """Test 1: Verify PostgreSQL connection succeeds."""
    assert check_database_connection() is True


def test_all_required_tables_exist() -> None:
    """All 8 Day 1 tables must exist in PostgreSQL."""
    expected_tables = {
        "products",
        "product_variants",
        "customers",
        "carts",
        "cart_items",
        "orders",
        "order_items",
        "returns",
    }
    inspector = inspect(get_engine())
    actual_tables = set(inspector.get_table_names())
    assert expected_tables.issubset(actual_tables), (
        f"Missing tables: {sorted(expected_tables - actual_tables)}"
    )


def test_seeded_product_catalog_meets_requirements(db_session: Session) -> None:
    """At least 100 products across at least 6 categories and multiple brands."""
    product_count = db_session.scalar(select(func.count(Product.product_id)))
    assert product_count is not None and product_count >= 100

    categories = set(db_session.scalars(select(Product.category).distinct()).all())
    assert set(VALID_CATEGORIES).issubset(categories)

    brands = set(db_session.scalars(select(Product.brand).distinct()).all())
    assert len(brands) >= 15


def test_seeded_customers_and_orders_meet_requirements(db_session: Session) -> None:
    """At least 20 customers, 40 orders, matching order items, and sample returns."""
    customer_count = db_session.scalar(select(func.count(Customer.customer_id)))
    order_count = db_session.scalar(select(func.count(Order.order_id)))
    order_item_count = db_session.scalar(select(func.count(OrderItem.order_item_id)))
    return_count = db_session.scalar(select(func.count(ReturnRequest.return_id)))

    assert customer_count is not None and customer_count >= 20
    assert order_count is not None and order_count >= 40
    assert order_item_count is not None and order_item_count >= 40
    assert return_count is not None and return_count >= 1


def test_product_variants_manage_per_size_stock(db_session: Session) -> None:
    """Every product has size variants, varied stock counts, and no negative stock."""
    products_without_variants = db_session.scalar(
        select(func.count(Product.product_id))
        .outerjoin(ProductVariant, Product.product_id == ProductVariant.product_id)
        .where(ProductVariant.variant_id.is_(None))
    )
    assert products_without_variants == 0

    negative_stock_count = db_session.scalar(
        select(func.count(ProductVariant.variant_id)).where(ProductVariant.stock < 0)
    )
    assert negative_stock_count == 0

    distinct_stock_values = set(db_session.scalars(select(ProductVariant.stock).distinct()).all())
    assert len(distinct_stock_values) >= 5


def test_foreign_key_relationships_work(db_session: Session) -> None:
    """Verify ORM relationships across products, customers, carts, orders, and returns."""
    # Product -> Variants
    shirt = db_session.scalar(
        select(Product).where(Product.category == "Shirts", Product.colour == "Black").limit(1)
    )
    assert shirt is not None
    assert len(shirt.variants) >= 4
    assert any(v.size == "40" for v in shirt.variants)

    # Customer -> Orders -> OrderItems
    customer = db_session.scalar(select(Customer).order_by(Customer.customer_id).limit(1))
    assert customer is not None
    assert len(customer.orders) >= 1

    first_order = customer.orders[0]
    assert len(first_order.items) >= 1
    expected_total = sum((item.price * item.quantity for item in first_order.items), Decimal("0.00"))
    assert first_order.total == expected_total

    # Return -> Order
    ret = db_session.scalar(select(ReturnRequest).limit(1))
    assert ret is not None
    assert ret.order is not None
    assert ret.order.order_id == ret.order_id

    # Cart -> CartItems -> Product
    cart = db_session.scalar(select(Cart).limit(1))
    assert cart is not None
    assert len(cart.items) >= 1
    assert cart.items[0].product is not None


def test_negative_stock_constraint_enforced(transactional_db_session: Session) -> None:
    """PostgreSQL CHECK (stock >= 0) must block negative stock values."""
    product = transactional_db_session.scalar(select(Product).limit(1))
    assert product is not None

    bad_variant = ProductVariant(product_id=product.product_id, size="TEST_NEG", stock=-1)
    transactional_db_session.add(bad_variant)
    with pytest.raises(IntegrityError):
        transactional_db_session.flush()
    transactional_db_session.rollback()


def test_duplicate_product_size_rejected(transactional_db_session: Session) -> None:
    """PostgreSQL UNIQUE (product_id, size) must block duplicate size rows."""
    existing_variant = transactional_db_session.scalar(select(ProductVariant).limit(1))
    assert existing_variant is not None

    duplicate = ProductVariant(
        product_id=existing_variant.product_id,
        size=existing_variant.size,
        stock=5,
    )
    transactional_db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        transactional_db_session.flush()
    transactional_db_session.rollback()


def test_invalid_foreign_key_rejected(transactional_db_session: Session) -> None:
    """PostgreSQL FOREIGN KEY must reject orphan product_variants."""
    orphan_variant = ProductVariant(product_id=9999999, size="40", stock=5)
    transactional_db_session.add(orphan_variant)
    with pytest.raises(IntegrityError):
        transactional_db_session.flush()
    transactional_db_session.rollback()


def test_duplicate_return_per_order_rejected(transactional_db_session: Session) -> None:
    """PostgreSQL UNIQUE (order_id) on `returns` blocks duplicate returns."""
    existing_return = transactional_db_session.scalar(select(ReturnRequest).limit(1))
    assert existing_return is not None

    dup_return = ReturnRequest(
        order_id=existing_return.order_id,
        reason="Duplicate return attempt",
        status="REQUESTED",
    )
    transactional_db_session.add(dup_return)
    with pytest.raises(IntegrityError):
        transactional_db_session.flush()
    transactional_db_session.rollback()
