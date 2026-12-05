"""
SQLAlchemy ORM model for `email_notifications` (Day 5 + Phase 3 Upgrade).

Stores a complete, production-grade audit log of every automated customer email:
- Tracks real delivery provider (`resend` | `smtp` | `log`).
- Clearly distinguishes live delivery (`is_simulated=False`) from dev log mode
  (`is_simulated=True`).
- Stores `provider_message_id`, `error_message`, `retry_count`, `sent_at`, and
  `html_body` so failed deliveries can be audited and safely retried.
- Enforces `idempotency_key` uniqueness to prevent duplicate order confirmation
  or shipping emails for the same order.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database import Base

VALID_EMAIL_EVENTS = (
    "ORDER_CONFIRMATION",
    "SHIPPING_UPDATE",
    "DELIVERY_UPDATE",
    "RETURN_REASON_PROMPT",
    "RETURN_CONFIRMATION",
    "RETURN_REJECTED",
    "SUPPORT_HANDOFF",
)

VALID_DELIVERY_STATUSES = (
    "PENDING",
    "LOGGED",
    "SENT",
    "FAILED",
)

VALID_EMAIL_PROVIDERS = (
    "log",
    "smtp",
    "resend",
)


class EmailNotification(Base):
    """Persistent audit log of automated customer emails."""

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
    html_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivery_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    provider: Mapped[str] = mapped_column(String(20), nullable=False, default="log")
    provider_message_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    reply_to_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    correlation_tag: Mapped[str | None] = mapped_column(String(80), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "event_type IN ('ORDER_CONFIRMATION', 'SHIPPING_UPDATE', 'DELIVERY_UPDATE', "
            "'RETURN_REASON_PROMPT', 'RETURN_CONFIRMATION', 'RETURN_REJECTED', 'SUPPORT_HANDOFF')",
            name="ck_email_notifications_valid_event",
        ),
        CheckConstraint(
            "delivery_status IN ('PENDING', 'LOGGED', 'SENT', 'FAILED')",
            name="ck_email_notifications_valid_status",
        ),
        CheckConstraint(
            "provider IN ('log', 'smtp', 'resend')",
            name="ck_email_notifications_valid_provider",
        ),
        Index("idx_email_notifications_customer_id", "customer_id"),
        Index("idx_email_notifications_order_id", "order_id"),
        Index("idx_email_notifications_event_type", "event_type"),
        Index("idx_email_notifications_delivery_status", "delivery_status"),
    )

    def __repr__(self) -> str:
        return (
            f"EmailNotification(notification_id={self.notification_id}, "
            f"event_type={self.event_type!r}, provider={self.provider!r}, "
            f"status={self.delivery_status!r}, recipient={self.recipient_email!r})"
        )
