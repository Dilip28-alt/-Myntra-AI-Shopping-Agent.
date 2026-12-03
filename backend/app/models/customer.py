"""
SQLAlchemy ORM model for `customers`.

Each customer has a unique email address, a single persistent shopping cart
(1-to-1 relationship), and zero or more orders (1-to-many relationship).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database import Base

if TYPE_CHECKING:
    from backend.app.models.cart import Cart
    from backend.app.models.order import Order


class Customer(Base):
    """Registered Myntra shopper profile."""

    __tablename__ = "customers"

    customer_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)

    # Relationships
    cart: Mapped[Cart | None] = relationship(
        back_populates="customer",
        uselist=False,
        cascade="all, delete-orphan",
    )
    orders: Mapped[list[Order]] = relationship(
        back_populates="customer",
        order_by="Order.created_at.desc()",
    )

    __table_args__ = (Index("idx_customers_city", "city"),)

    def __repr__(self) -> str:
        return f"Customer(customer_id={self.customer_id}, name={self.name!r}, email={self.email!r})"
