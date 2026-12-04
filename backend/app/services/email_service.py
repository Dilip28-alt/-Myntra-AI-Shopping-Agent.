"""
Day 5 Email Automation & Email-Based Return Processing Service.

Supports two clean delivery modes configured via `.env`:
- `EMAIL_MODE=log` (default): Persists every email to PostgreSQL `email_notifications`
  with `delivery_status='LOGGED'` so local demos & automated tests work with zero SMTP setup.
- `EMAIL_MODE=smtp`: Sends real TLS emails using Python's built-in `smtplib` when
  `SMTP_HOST`, `SMTP_USER`, and `SMTP_PASSWORD` are set, and records `SENT` / `FAILED`
  in PostgreSQL `email_notifications`.

Automated workflows implemented:
1. Order Confirmation email (triggered automatically on `place_order_service`).
2. Shipping & Delivery Update emails (`send_shipping_update_email`).
3. Return Confirmation / Rejection emails (`send_return_confirmation_email`).
4. Inbound Email-Based Return Processing (`process_inbound_return_email`):
   - Authenticates sender strictly by matching `customers.email`.
   - Extracts `order_id` from subject/body (`Order #123`).
   - Enforces ALL backend return rules (ownership, delivered, <=15 days, no duplicate).
   - Creates `ReturnRequest` in PostgreSQL & sends an automated reply email.
"""

from __future__ import annotations

import logging
import re
import smtplib
from email.message import EmailMessage
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.models import Customer, EmailNotification, Order, ReturnRequest
from backend.app.utils.exceptions import NotFoundError, ShoppingAppError, ValidationError

logger = logging.getLogger(__name__)

ORDER_ID_PATTERN = re.compile(r"order\s*(?:id|no\.?|number|#)?\s*[:#-]?\s*(\d+)", re.IGNORECASE)


class EmailNotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    notification_id: int
    customer_id: int
    order_id: int | None = None
    event_type: str
    recipient_email: str
    subject: str
    body: str
    delivery_status: str
    created_at: Any


class InboundReturnEmailRequest(BaseModel):
    sender_email: str = Field(..., min_length=5, max_length=255)
    subject: str = Field(..., min_length=3, max_length=255)
    body: str = Field(..., min_length=5, max_length=2000)


class InboundReturnEmailResult(BaseModel):
    accepted: bool
    order_id: int | None = None
    return_id: int | None = None
    status: str
    message: str
    reply_notification: EmailNotificationOut | None = None


def _deliver_email_via_smtp(*, recipient: str, subject: str, body: str) -> str:
    """Attempt real SMTP TLS delivery if EMAIL_MODE=smtp and SMTP_HOST is configured."""
    settings = get_settings()
    if settings.email_mode != "smtp" or not settings.smtp_host:
        return "LOGGED"

    msg = EmailMessage()
    msg["From"] = settings.smtp_from_email
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
            server.starttls()
            if settings.smtp_user and settings.smtp_password:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return "SENT"
    except Exception as exc:
        logger.warning("SMTP delivery failed for %s: %s", recipient, exc)
        return "FAILED"


def record_and_send_email(
    db: Session,
    *,
    customer_id: int,
    recipient_email: str,
    event_type: str,
    subject: str,
    body: str,
    order_id: int | None = None,
    commit: bool = True,
) -> EmailNotificationOut:
    """Send (or log) an automated email and store an audit record in PostgreSQL."""
    delivery_status = _deliver_email_via_smtp(
        recipient=recipient_email,
        subject=subject,
        body=body,
    )
    notif = EmailNotification(
        customer_id=customer_id,
        order_id=order_id,
        event_type=event_type,
        recipient_email=recipient_email,
        subject=subject,
        body=body,
        delivery_status=delivery_status,
    )
    db.add(notif)
    if commit:
        db.commit()
        db.refresh(notif)
    else:
        db.flush()
    return EmailNotificationOut.model_validate(notif)


def send_order_confirmation_email(db: Session, order: Order, customer: Customer) -> EmailNotificationOut:
    """Send automated order confirmation email right after order placement."""
    item_lines = [
        f"  - {item.product.brand if item.product else ''} "
        f"{item.product.name if item.product else f'Product #{item.product_id}'} "
        f"(Size {item.size} x {item.quantity}) — ₹{item.price * item.quantity:.2f}"
        for item in order.items
    ]
    subject = f"Myntra AI Order Confirmed — Order #{order.order_id}"
    body = (
        f"Hi {customer.name},\n\n"
        f"Thank you for shopping with Myntra AI! Your order #{order.order_id} has been confirmed.\n\n"
        f"Items:\n" + "\n".join(item_lines) + "\n\n"
        f"Official Total: ₹{order.total:.2f}\n"
        f"Delivery Address: {order.delivery_address}\n\n"
        f"We will send you another email as soon as your package ships.\n"
        f"— Myntra AI Shopping Team"
    )
    return record_and_send_email(
        db,
        customer_id=customer.customer_id,
        recipient_email=customer.email,
        event_type="ORDER_CONFIRMATION",
        subject=subject,
        body=body,
        order_id=order.order_id,
        commit=True,
    )


def send_shipping_update_email(
    db: Session,
    *,
    order: Order,
    customer: Customer,
    carrier: str = "Myntra Express",
    tracking_code: str | None = None,
) -> EmailNotificationOut:
    """Send automated shipping or delivery update email when an order status advances."""
    event_type = "DELIVERY_UPDATE" if order.status == "DELIVERED" else "SHIPPING_UPDATE"
    code = tracking_code or f"MYN{order.order_id:06d}"

    if order.status == "DELIVERED":
        subject = f"Your Myntra Order #{order.order_id} Has Been Delivered!"
        body = (
            f"Hi {customer.name},\n\n"
            f"Great news! Your order #{order.order_id} (₹{order.total:.2f}) has been delivered to:\n"
            f"{order.delivery_address}\n\n"
            f"Need a return? You have 15 days from delivery to start a return via chat or email.\n"
            f"— Myntra AI Shopping Team"
        )
    else:
        subject = f"Shipping Update: Order #{order.order_id} is now {order.status}"
        body = (
            f"Hi {customer.name},\n\n"
            f"Your Myntra order #{order.order_id} is now {order.status}!\n"
            f"Carrier: {carrier}\n"
            f"Tracking ID: {code}\n"
            f"Delivery Address: {order.delivery_address}\n\n"
            f"— Myntra AI Shopping Team"
        )

    return record_and_send_email(
        db,
        customer_id=customer.customer_id,
        recipient_email=customer.email,
        event_type=event_type,
        subject=subject,
        body=body,
        order_id=order.order_id,
        commit=True,
    )


def send_return_confirmation_email(
    db: Session,
    *,
    order: Order,
    customer: Customer,
    ret: ReturnRequest,
) -> EmailNotificationOut:
    """Send automated return confirmation email after return request creation."""
    subject = f"Return Request #{ret.return_id} Received — Order #{order.order_id}"
    body = (
        f"Hi {customer.name},\n\n"
        f"Your return request (#{ret.return_id}) for Order #{order.order_id} has been registered.\n"
        f"Reason: {ret.reason}\n"
        f"Current Status: {ret.status}\n\n"
        f"Our courier partner will contact you for pickup shortly.\n"
        f"— Myntra AI Shopping Team"
    )
    return record_and_send_email(
        db,
        customer_id=customer.customer_id,
        recipient_email=customer.email,
        event_type="RETURN_CONFIRMATION",
        subject=subject,
        body=body,
        order_id=order.order_id,
        commit=True,
    )


def list_customer_notifications(db: Session, customer_id: int) -> list[EmailNotificationOut]:
    """List automated email notifications strictly belonging to the authenticated customer."""
    stmt = (
        select(EmailNotification)
        .where(EmailNotification.customer_id == customer_id)
        .order_by(EmailNotification.created_at.desc(), EmailNotification.notification_id.desc())
        .limit(50)
    )
    rows = db.scalars(stmt).all()
    return [EmailNotificationOut.model_validate(r) for r in rows]


def process_inbound_return_email(
    db: Session,
    *,
    sender_email: str,
    subject: str,
    body: str,
) -> InboundReturnEmailResult:
    """
    Process an automated email-based return request.

    Security & Business Rules:
    1. Identifies the customer STRICTLY by `customers.email == sender_email`
       (never trusts an arbitrary customer_id in the email body).
    2. Extracts `order_id` from subject/body using strict regex.
    3. Invokes `start_return_service()` which enforces ownership, delivered status,
       15-day delivery window, and no duplicate returns.
    4. Sends and logs an automated confirmation OR polite policy-rejection reply email.
    """
    from backend.app.services.order_service import start_return_service

    clean_email = sender_email.strip().lower()
    customer = db.scalar(select(Customer).where(func.lower(Customer.email) == clean_email))
    if customer is None:
        raise NotFoundError(f"No registered customer account matches email '{sender_email}'.")

    match = ORDER_ID_PATTERN.search(f"{subject}\n{body}")
    if not match:
        raise ValidationError(
            "Could not find an order number in the email. Please include e.g. 'Order #12' in the subject or body."
        )
    order_id = int(match.group(1))
    reason = body.strip()

    try:
        ret = start_return_service(
            db,
            customer_id=customer.customer_id,
            order_id=order_id,
            reason=reason,
        )
        # Fetch the return confirmation notification automatically logged by start_return_service
        latest = db.scalar(
            select(EmailNotification)
            .where(
                EmailNotification.customer_id == customer.customer_id,
                EmailNotification.order_id == order_id,
                EmailNotification.event_type == "RETURN_CONFIRMATION",
            )
            .order_by(EmailNotification.notification_id.desc())
            .limit(1)
        )
        return InboundReturnEmailResult(
            accepted=True,
            order_id=order_id,
            return_id=ret.return_id,
            status=ret.status,
            message=f"Return request #{ret.return_id} created for Order #{order_id}.",
            reply_notification=EmailNotificationOut.model_validate(latest) if latest else None,
        )
    except ShoppingAppError as exc:
        # Log polite automated rejection email (do not expose another customer's private order details)
        reply = record_and_send_email(
            db,
            customer_id=customer.customer_id,
            recipient_email=customer.email,
            event_type="RETURN_REJECTED",
            subject=f"Return Request Update — Order #{order_id}",
            body=(
                f"Hi {customer.name},\n\n"
                f"We received your email return request for Order #{order_id}, however we could not "
                f"process it for the following reason:\n{exc.message}\n\n"
                f"If you need further help, reply to connect with our human support team.\n"
                f"— Myntra AI Shopping Team"
            ),
            order_id=order_id if exc.error_code != "ACCESS_DENIED" else None,
            commit=True,
        )
        return InboundReturnEmailResult(
            accepted=False,
            order_id=order_id,
            return_id=None,
            status="REJECTED",
            message=exc.message,
            reply_notification=reply,
        )
