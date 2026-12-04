"""
Day 6 Admin Dashboard & Customer Human Support Handoff API routers.

Security:
- Every `/api/admin/*` route requires a valid `X-Admin-Key` header verified
  with constant-time comparison against `ADMIN_API_KEY` from `.env`.
- Customer support handoff (`POST /api/support/handoff`) is scoped strictly to
  the authenticated customer context (`get_current_customer`).
"""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_customer
from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.models import Customer
from backend.app.services.admin_service import (
    AdminAnalyticsOut,
    AdminOrderOut,
    AdminReturnOut,
    ChatLogOut,
    CreateSupportHandoffRequest,
    SupportTicketOut,
    UpdateOrderStatusRequest,
    UpdateReturnStatusRequest,
    UpdateSupportTicketRequest,
    admin_update_order_status,
    admin_update_return_status,
    admin_update_support_ticket,
    create_support_ticket_service,
    get_admin_analytics,
    list_admin_chat_logs,
    list_admin_orders,
    list_admin_returns,
    list_admin_support_tickets,
    list_all_notifications_admin,
)
from backend.app.services.email_service import EmailNotificationOut
from backend.app.utils.exceptions import AccessDeniedError

admin_router = APIRouter(prefix="/api/admin", tags=["Admin Dashboard"])
support_router = APIRouter(prefix="/api/support", tags=["Human Support Handoff"])


def require_admin_key(x_admin_key: str | None = Header(default=None, alias="X-Admin-Key")) -> None:
    """Verify the admin API key using constant-time comparison."""
    expected = get_settings().admin_api_key
    if not x_admin_key or not secrets.compare_digest(x_admin_key.strip(), expected):
        raise AccessDeniedError("Valid X-Admin-Key header is required to access admin endpoints.")


@support_router.post(
    "/handoff",
    response_model=SupportTicketOut,
    summary="Escalate a customer issue to the human support queue",
)
def customer_support_handoff(
    payload: CreateSupportHandoffRequest,
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> SupportTicketOut:
    return create_support_ticket_service(
        db,
        customer_id=current_customer.customer_id,
        issue_summary=payload.issue_summary,
        order_id=payload.order_id,
        session_id=payload.session_id,
        priority=payload.priority,
    )


@admin_router.get(
    "/analytics",
    response_model=AdminAnalyticsOut,
    dependencies=[Depends(require_admin_key)],
    summary="Get live operational & AI analytics",
)
def admin_analytics_endpoint(db: Session = Depends(get_db)) -> AdminAnalyticsOut:
    return get_admin_analytics(db)


@admin_router.get(
    "/orders",
    response_model=list[AdminOrderOut],
    dependencies=[Depends(require_admin_key)],
    summary="List all orders for admin management",
)
def admin_orders_endpoint(
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[AdminOrderOut]:
    return list_admin_orders(db, status=status)


@admin_router.patch(
    "/orders/{order_id}/status",
    response_model=AdminOrderOut,
    dependencies=[Depends(require_admin_key)],
    summary="Update order status (triggers shipping/delivery email notifications)",
)
def admin_update_order_status_endpoint(
    order_id: int,
    payload: UpdateOrderStatusRequest,
    db: Session = Depends(get_db),
) -> AdminOrderOut:
    return admin_update_order_status(db, order_id=order_id, new_status=payload.status)


@admin_router.get(
    "/returns",
    response_model=list[AdminReturnOut],
    dependencies=[Depends(require_admin_key)],
    summary="List all return requests",
)
def admin_returns_endpoint(
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[AdminReturnOut]:
    return list_admin_returns(db, status=status)


@admin_router.patch(
    "/returns/{return_id}/status",
    response_model=AdminReturnOut,
    dependencies=[Depends(require_admin_key)],
    summary="Advance return request status",
)
def admin_update_return_status_endpoint(
    return_id: int,
    payload: UpdateReturnStatusRequest,
    db: Session = Depends(get_db),
) -> AdminReturnOut:
    return admin_update_return_status(db, return_id=return_id, new_status=payload.status)


@admin_router.get(
    "/chats",
    response_model=list[ChatLogOut],
    dependencies=[Depends(require_admin_key)],
    summary="Monitor AI shopping assistant conversations",
)
def admin_chats_endpoint(db: Session = Depends(get_db)) -> list[ChatLogOut]:
    return list_admin_chat_logs(db)


@admin_router.get(
    "/support-tickets",
    response_model=list[SupportTicketOut],
    dependencies=[Depends(require_admin_key)],
    summary="List human support handoff tickets",
)
def admin_support_tickets_endpoint(
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[SupportTicketOut]:
    return list_admin_support_tickets(db, status=status)


@admin_router.patch(
    "/support-tickets/{ticket_id}",
    response_model=SupportTicketOut,
    dependencies=[Depends(require_admin_key)],
    summary="Assign agent or resolve a human support ticket",
)
def admin_update_support_ticket_endpoint(
    ticket_id: int,
    payload: UpdateSupportTicketRequest,
    db: Session = Depends(get_db),
) -> SupportTicketOut:
    return admin_update_support_ticket(
        db,
        ticket_id=ticket_id,
        status=payload.status,
        assigned_agent=payload.assigned_agent,
        resolution_notes=payload.resolution_notes,
    )


@admin_router.get(
    "/notifications",
    response_model=list[EmailNotificationOut],
    dependencies=[Depends(require_admin_key)],
    summary="Audit log of automated customer emails",
)
def admin_notifications_endpoint(db: Session = Depends(get_db)) -> list[EmailNotificationOut]:
    return list_all_notifications_admin(db)
