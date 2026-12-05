"""
Phase 3 Multi-Customer Outbound Email Delivery & Inbound Return Service.

Key Guarantees:
1. NEVER hardcodes any customer email address — every email is sent strictly to the
   registered `customer.email` fetched from PostgreSQL for that customer/order.
2. Supports three clean providers via `EMAIL_MODE` in `.env`:
   - `EMAIL_MODE=resend`: Real HTML + text delivery via Resend REST API (`httpx`).
   - `EMAIL_MODE=smtp`: Real TLS multipart HTML + text delivery via SMTP (e.g. Gmail SMTP).
   - `EMAIL_MODE=log` (default): Offline audit logging with `is_simulated=True` and
     `delivery_status='LOGGED'` — NEVER falsely claims real delivery (`SENT`).
3. Duplicate Prevention (`idempotency_key`): Prevents sending duplicate order confirmation,
   shipping update, or delivery update emails for the same order.
4. Safe Retry (`retry_email_notification_service`): Allows authenticated admins to retry
   `FAILED` (or `LOGGED`) notifications without creating duplicate rows or re-sending
   already-`SENT` emails.
"""

from __future__ import annotations

import logging
import re
import smtplib
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.models import Customer, EmailNotification, Order, ReturnRequest
from backend.app.utils.email_templates import (
    render_order_confirmation_email,
    render_return_confirmation_email,
    render_return_reason_prompt_email,
    render_return_rejected_email,
    render_shipping_or_delivery_email,
)
from backend.app.utils.exceptions import NotFoundError, ShoppingAppError, ValidationError

logger = logging.getLogger(__name__)

ORDER_ID_PATTERN = re.compile(r"order\s*(?:id|no\.?|number|#)?\s*[:#-]?\s*(\d+)", re.IGNORECASE)
RESEND_API_ENDPOINT = "https://api.resend.com/emails"


class EmailNotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    notification_id: int
    customer_id: int
    order_id: int | None = None
    event_type: str
    recipient_email: str
    subject: str
    body: str
    html_body: str | None = None
    delivery_status: str
    provider: str = "log"
    provider_message_id: str | None = None
    reply_to_address: str | None = None
    correlation_tag: str | None = None
    is_simulated: bool = True
    error_message: str | None = None
    retry_count: int = 0
    idempotency_key: str | None = None
    sent_at: Any = None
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


@dataclass(frozen=True)
class DeliveryAttemptResult:
    provider: str
    delivery_status: str
    is_simulated: bool
    provider_message_id: str | None = None
    error_message: str | None = None
    sent_at: datetime | None = None


def _deliver_via_resend(
    *,
    recipient: str,
    subject: str,
    text_body: str,
    html_body: str | None,
    reply_to: str | None,
    correlation_tag: str | None,
) -> DeliveryAttemptResult:
    """Send a real email through the Resend HTTPS API."""
    settings = get_settings()
    if not settings.resend_api_key:
        return DeliveryAttemptResult(
            provider="resend",
            delivery_status="FAILED",
            is_simulated=False,
            error_message="RESEND_API_KEY is not configured in .env.",
        )

    payload: dict[str, Any] = {
        "from": settings.email_from or settings.smtp_from_email,
        "to": [recipient],
        "subject": subject,
        "text": text_body,
    }
    if html_body:
        payload["html"] = html_body
    if reply_to:
        payload["reply_to"] = reply_to
    if correlation_tag:
        payload["headers"] = {"X-Myntra-Order-Ref": correlation_tag}

    try:
        response = httpx.post(
            RESEND_API_ENDPOINT,
            headers={
                "Authorization": f"Bearer {settings.resend_api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=15.0,
        )
        if 200 <= response.status_code < 300:
            data = response.json() if response.content else {}
            return DeliveryAttemptResult(
                provider="resend",
                delivery_status="SENT",
                is_simulated=False,
                provider_message_id=str(data.get("id") or ""),
                sent_at=datetime.now(timezone.utc),
            )
        err_detail = response.text[:500]
        logger.warning("Resend delivery failed (%s) for %s: %s", response.status_code, recipient, err_detail)
        return DeliveryAttemptResult(
            provider="resend",
            delivery_status="FAILED",
            is_simulated=False,
            error_message=f"Resend HTTP {response.status_code}: {err_detail}",
        )
    except Exception as exc:
        logger.warning("Resend network error for %s: %s", recipient, exc)
        return DeliveryAttemptResult(
            provider="resend",
            delivery_status="FAILED",
            is_simulated=False,
            error_message=f"Resend exception: {exc}",
        )


def _deliver_via_smtp(
    *,
    recipient: str,
    subject: str,
    text_body: str,
    html_body: str | None,
    reply_to: str | None,
    correlation_tag: str | None,
) -> DeliveryAttemptResult:
    """Send a real TLS multipart HTML + plain-text email via SMTP (e.g. Gmail SMTP)."""
    settings = get_settings()
    if not settings.smtp_host:
        return DeliveryAttemptResult(
            provider="smtp",
            delivery_status="FAILED",
            is_simulated=False,
            error_message="SMTP_HOST is not configured in .env.",
        )

    msg = EmailMessage()
    sender_header = settings.email_from or settings.smtp_from_email or settings.smtp_user
    # Gmail SMTP rejects From headers whose domain doesn't match the authenticated account
    if settings.smtp_user and "local" in sender_header.lower():
        sender_header = f"Myntra AI Shopping <{settings.smtp_user}>"

    msg_id = make_msgid(domain="myntra-ai.local")
    msg["Message-ID"] = msg_id
    msg["From"] = sender_header
    msg["To"] = recipient
    msg["Subject"] = subject
    if reply_to:
        msg["Reply-To"] = reply_to
    if correlation_tag:
        msg["X-Myntra-Order-Ref"] = correlation_tag

    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            if settings.smtp_user and settings.smtp_password:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return DeliveryAttemptResult(
            provider="smtp",
            delivery_status="SENT",
            is_simulated=False,
            provider_message_id=msg_id,
            sent_at=datetime.now(timezone.utc),
        )
    except Exception as exc:
        logger.warning("SMTP delivery failed for %s: %s", recipient, exc)
        return DeliveryAttemptResult(
            provider="smtp",
            delivery_status="FAILED",
            is_simulated=False,
            error_message=f"SMTP error: {exc}",
        )


def _dispatch_email(
    *,
    recipient: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    reply_to: str | None = None,
    correlation_tag: str | None = None,
) -> DeliveryAttemptResult:
    """Dispatch email through the configured provider (`resend`, `smtp`, or `log`)."""
    settings = get_settings()
    mode = (settings.email_mode or "log").strip().lower()

    if mode == "resend":
        return _deliver_via_resend(
            recipient=recipient,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            reply_to=reply_to,
            correlation_tag=correlation_tag,
        )
    if mode == "smtp":
        return _deliver_via_smtp(
            recipient=recipient,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            reply_to=reply_to,
            correlation_tag=correlation_tag,
        )

    # Default offline dev/test mode: clearly flagged as simulated (`is_simulated=True`)
    return DeliveryAttemptResult(
        provider="log",
        delivery_status="LOGGED",
        is_simulated=True,
        provider_message_id=None,
        error_message=None,
        sent_at=None,
    )


def record_and_send_email(
    db: Session,
    *,
    customer_id: int,
    recipient_email: str,
    event_type: str,
    subject: str,
    body: str,
    html_body: str | None = None,
    order_id: int | None = None,
    reply_to_address: str | None = None,
    correlation_tag: str | None = None,
    idempotency_key: str | None = None,
    commit: bool = True,
) -> EmailNotificationOut:
    """
    Create a durable audit record, prevent duplicate sends via `idempotency_key`,
    attempt real or logged delivery, and persist the exact outcome.
    """
    clean_recipient = recipient_email.strip()
    if not clean_recipient or "@" not in clean_recipient:
        raise ValidationError(f"Invalid recipient email address: '{recipient_email}'.")

    # Duplicate prevention: if an idempotency_key was already recorded, return it without re-sending!
    if idempotency_key:
        existing = db.scalar(
            select(EmailNotification).where(EmailNotification.idempotency_key == idempotency_key)
        )
        if existing is not None:
            logger.info(
                "Skipping duplicate email for idempotency_key=%s (notification_id=%s, status=%s)",
                idempotency_key,
                existing.notification_id,
                existing.delivery_status,
            )
            return EmailNotificationOut.model_validate(existing)

    settings = get_settings()
    active_provider = settings.email_mode if settings.email_mode in ("resend", "smtp", "log") else "log"

    notif = EmailNotification(
        customer_id=customer_id,
        order_id=order_id,
        event_type=event_type,
        recipient_email=clean_recipient,
        subject=subject,
        body=body,
        html_body=html_body,
        delivery_status="PENDING",
        provider=active_provider,
        reply_to_address=reply_to_address,
        correlation_tag=correlation_tag,
        is_simulated=(active_provider == "log"),
        retry_count=0,
        idempotency_key=idempotency_key,
    )
    db.add(notif)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if idempotency_key:
            existing = db.scalar(
                select(EmailNotification).where(EmailNotification.idempotency_key == idempotency_key)
            )
            if existing is not None:
                return EmailNotificationOut.model_validate(existing)
        raise

    # Attempt outbound delivery
    attempt = _dispatch_email(
        recipient=clean_recipient,
        subject=subject,
        text_body=body,
        html_body=html_body,
        reply_to=reply_to_address,
        correlation_tag=correlation_tag,
    )
    notif.provider = attempt.provider
    notif.delivery_status = attempt.delivery_status
    notif.is_simulated = attempt.is_simulated
    notif.provider_message_id = attempt.provider_message_id
    notif.error_message = attempt.error_message
    notif.sent_at = attempt.sent_at

    if commit:
        db.commit()
        db.refresh(notif)
    else:
        db.flush()
    return EmailNotificationOut.model_validate(notif)


def retry_email_notification_service(db: Session, *, notification_id: int) -> EmailNotificationOut:
    """
    Safely retry a FAILED (or previously simulated LOGGED) email notification.
    Never re-sends an email that already succeeded (`delivery_status == 'SENT'`).
    """
    notif = db.get(EmailNotification, notification_id)
    if notif is None:
        raise NotFoundError(f"Email notification #{notification_id} was not found.")

    if notif.delivery_status == "SENT" and not notif.is_simulated:
        raise ValidationError(
            f"Email notification #{notification_id} was already delivered (SENT) and cannot be duplicated."
        )

    attempt = _dispatch_email(
        recipient=notif.recipient_email,
        subject=notif.subject,
        text_body=notif.body,
        html_body=notif.html_body,
        reply_to=notif.reply_to_address,
        correlation_tag=notif.correlation_tag,
    )
    notif.retry_count = (notif.retry_count or 0) + 1
    notif.provider = attempt.provider
    notif.delivery_status = attempt.delivery_status
    notif.is_simulated = attempt.is_simulated
    notif.provider_message_id = attempt.provider_message_id
    notif.error_message = attempt.error_message
    notif.sent_at = attempt.sent_at

    db.commit()
    db.refresh(notif)
    return EmailNotificationOut.model_validate(notif)


def send_order_confirmation_email(db: Session, order: Order, customer: Customer) -> EmailNotificationOut:
    """Send automated Order Confirmation email strictly to the order owner's registered email."""
    rendered = render_order_confirmation_email(order, customer)
    return record_and_send_email(
        db,
        customer_id=customer.customer_id,
        recipient_email=customer.email,
        event_type="ORDER_CONFIRMATION",
        subject=rendered.subject,
        body=rendered.text_body,
        html_body=rendered.html_body,
        order_id=order.order_id,
        reply_to_address=rendered.reply_to,
        correlation_tag=rendered.correlation_tag,
        idempotency_key=f"order_confirmation:{order.order_id}",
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
    """Send automated Shipping or Delivery Update email strictly to the order owner's registered email."""
    event_type = "DELIVERY_UPDATE" if order.status == "DELIVERED" else "SHIPPING_UPDATE"
    idempotency_key = (
        f"delivery_update:{order.order_id}"
        if order.status == "DELIVERED"
        else f"shipping_update:{order.order_id}"
    )
    rendered = render_shipping_or_delivery_email(
        order,
        customer,
        carrier=carrier,
        tracking_code=tracking_code,
    )
    return record_and_send_email(
        db,
        customer_id=customer.customer_id,
        recipient_email=customer.email,
        event_type=event_type,
        subject=rendered.subject,
        body=rendered.text_body,
        html_body=rendered.html_body,
        order_id=order.order_id,
        reply_to_address=rendered.reply_to,
        correlation_tag=rendered.correlation_tag,
        idempotency_key=idempotency_key,
        commit=True,
    )


def send_return_reason_prompt_email(
    db: Session,
    *,
    order: Order,
    customer: Customer,
) -> EmailNotificationOut:
    """Send Step 1 prompt asking the customer to reply with their return reason."""
    rendered = render_return_reason_prompt_email(order, customer)
    return record_and_send_email(
        db,
        customer_id=customer.customer_id,
        recipient_email=customer.email,
        event_type="RETURN_REASON_PROMPT",
        subject=rendered.subject,
        body=rendered.text_body,
        html_body=rendered.html_body,
        order_id=order.order_id,
        reply_to_address=rendered.reply_to,
        correlation_tag=rendered.correlation_tag,
        commit=True,
    )


def send_return_confirmation_email(
    db: Session,
    *,
    order: Order,
    customer: Customer,
    ret: ReturnRequest,
) -> EmailNotificationOut:
    """Send automated Return Confirmation email after return request creation."""
    rendered = render_return_confirmation_email(order, customer, ret)
    return record_and_send_email(
        db,
        customer_id=customer.customer_id,
        recipient_email=customer.email,
        event_type="RETURN_CONFIRMATION",
        subject=rendered.subject,
        body=rendered.text_body,
        html_body=rendered.html_body,
        order_id=order.order_id,
        reply_to_address=rendered.reply_to,
        correlation_tag=rendered.correlation_tag,
        idempotency_key=f"return_confirmation:{ret.return_id}",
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
    Process an automated email-based return request (legacy single-step helper
    preserved for Day 5 compatibility; Phase 4 adds the verified two-step webhook).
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
        rendered = render_return_rejected_email(
            customer=customer,
            order_id=order_id,
            reason_message=exc.message,
        )
        reply = record_and_send_email(
            db,
            customer_id=customer.customer_id,
            recipient_email=customer.email,
            event_type="RETURN_REJECTED",
            subject=rendered.subject,
            body=rendered.text_body,
            html_body=rendered.html_body,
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
