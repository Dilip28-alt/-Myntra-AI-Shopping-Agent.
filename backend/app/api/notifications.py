"""Day 5 Email Notification & Email-Based Return Processing API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_customer
from backend.app.database import get_db
from backend.app.models import Customer
from backend.app.services.email_service import (
    EmailNotificationOut,
    InboundReturnEmailRequest,
    InboundReturnEmailResult,
    list_customer_notifications,
    process_inbound_return_email,
)

router = APIRouter(prefix="/api", tags=["Email Automation"])


@router.get(
    "/notifications",
    response_model=list[EmailNotificationOut],
    summary="List automated email notifications for the authenticated customer",
)
def get_my_notifications(
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> list[EmailNotificationOut]:
    return list_customer_notifications(db, customer_id=current_customer.customer_id)


@router.post(
    "/emails/inbound-return",
    response_model=InboundReturnEmailResult,
    summary="Process an inbound customer return email and send automated reply",
)
def inbound_return_email_webhook(
    payload: InboundReturnEmailRequest,
    db: Session = Depends(get_db),
) -> InboundReturnEmailResult:
    return process_inbound_return_email(
        db,
        sender_email=payload.sender_email,
        subject=payload.subject,
        body=payload.body,
    )
