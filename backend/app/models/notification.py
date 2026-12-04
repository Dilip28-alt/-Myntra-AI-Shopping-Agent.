"""
SQLAlchemy ORM model for `email_notifications` (Day 5 Email Automation).

Stores a complete audit log of every automated email sent (or logged in dev mode)
for order confirmations, shipping/delivery updates, return confirmations/rejections,
and human support escalations.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database import Base

VALID_EMAIL_EVENTS = (
    "ORDER_CONFIRMATION",
    "SHIPPING_UPDATE",
    "DELIVERY_UPDATE",
    "RETURN_CONFIRMATION",
    "RETURN_REJECTED",
    "SUPPORT_HANDOFF",
)

VALID_DELIVERY_STATUSES = (
    "LOGGED",
    "SENT",
    "FAILED",
)


class EmailNotification(Base):
    """Persistent log of automated customer emails."""

    __tablename__ = "email_notifications"

    notification_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("customers.customer_id", ondelete="CASCADE"),
        nullable=False,
    )
    order_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("orders.order_id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    recipient_email: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(20), nullable=False, default="LOGGED")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "event_type IN ('ORDER_CONFIRMATION', 'SHIPPING_UPDATE', 'DELIVERY_UPDATE', "
            "'RETURN_CONFIRMATION', 'RETURN_REJECTED', 'SUPPORT_HANDOFF')",
            name="ck_email_notifications_valid_event",
        ),
        CheckConstraint(
            "delivery_status IN ('LOGGED', 'SENT', 'FAILED')",
            name="ck_email_notifications_valid_status",
        ),
        Index("idx_email_notifications_customer_id", "customer_id"),
        Index("idx_email_notifications_order_id", "order_id"),
        Index("idx_email_notifications_event_type", "event_type"),
    )

    def __repr__(self) -> str:
        return (
            f"EmailNotification(notification_id={self.notification_id}, "
            f"event_type={self.event_type!r}, recipient={self.recipient_email!r})"
        )
