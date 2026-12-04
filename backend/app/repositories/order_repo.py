"""
PostgreSQL repository for `pending_checkouts`, `orders`, `order_items`, and `returns`.

Security note:
- Order lookups enforce `Order.customer_id == customer_id` or return ownership metadata
  so services can strictly block cross-customer access.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.models import Customer, Order, OrderItem, PendingCheckout, ReturnRequest


def get_customer_by_id(db: Session, customer_id: int) -> Customer | None:
    """Fetch an authenticated customer record from PostgreSQL."""
    return db.scalar(select(Customer).where(Customer.customer_id == customer_id))


def get_pending_checkout_by_customer(
    db: Session,
    customer_id: int,
    *,
    for_update: bool = False,
) -> PendingCheckout | None:
    """Fetch the customer's pending checkout state (optionally locking it for update)."""
    stmt = select(PendingCheckout).where(PendingCheckout.customer_id == customer_id)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_order_by_id(db: Session, order_id: int) -> Order | None:
    """Fetch an order with its items, products, and return record (always fresh)."""
    stmt = (
        select(Order)
        .options(
            selectinload(Order.items).selectinload(OrderItem.product),
            selectinload(Order.return_request),
        )
        .where(Order.order_id == order_id)
        .execution_options(populate_existing=True)
    )
    return db.scalar(stmt)


def get_orders_by_customer(db: Session, customer_id: int) -> list[Order]:
    """Fetch all orders owned by a specific customer, newest first."""
    stmt = (
        select(Order)
        .options(
            selectinload(Order.items).selectinload(OrderItem.product),
            selectinload(Order.return_request),
        )
        .where(Order.customer_id == customer_id)
        .order_by(Order.created_at.desc(), Order.order_id.desc())
    )
    return list(db.scalars(stmt).all())


def get_return_by_order_id(db: Session, order_id: int) -> ReturnRequest | None:
    """Check whether a return request already exists for an order."""
    return db.scalar(select(ReturnRequest).where(ReturnRequest.order_id == order_id))
