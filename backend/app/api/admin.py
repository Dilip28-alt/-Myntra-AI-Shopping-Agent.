"""
Admin Dashboard & Customer Human Support Handoff API routers.

Security (Upgraded in Phase 2):
- Every `/api/admin/*` route requires an authenticated `ADMIN` user via
  `Depends(require_admin_user)` (signed JWT + active PostgreSQL session + `role == 'ADMIN'`).
- Ordinary `CUSTOMER` accounts receive HTTP `403 ACCESS_DENIED` on all admin routes.
- Customer support handoff (`POST /api/support/handoff`) requires an authenticated
  `CUSTOMER` session (`Depends(get_current_customer)`).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_customer, require_admin_user
from backend.app.database import get_db
from backend.app.models import Customer
from backend.app.schemas.auth import (
    CreatedInvitationOut,
    CreateInvitationRequest,
    InvitationCodeOut,
)
from backend.app.services.admin_service import (
    AdminAnalyticsOut,
    AdminOrderOut,
    AdminReturnOut,
    AdminTicketReplyOut,
    AdminTicketReplyRequest,
    ChatLogOut,
    CreateSupportHandoffRequest,
    DailyAnalyticsReportOut,
    SupportTicketDetailOut,
    SupportTicketOut,
    ToolExecutionLogOut,
    UpdateOrderStatusRequest,
    UpdateReturnStatusRequest,
    UpdateSupportTicketRequest,
    admin_reply_to_support_ticket,
    admin_update_order_status,
    admin_update_return_status,
    admin_update_support_ticket,
    create_support_ticket_service,
    get_admin_analytics,
    get_admin_daily_analytics,
    get_admin_support_ticket_detail,
    list_admin_chat_logs,
    list_admin_orders,
    list_admin_returns,
    list_admin_support_tickets,
    list_admin_tool_logs,
    list_all_notifications_admin,
)
from backend.app.services.auth_service import (
    create_admin_invitation_service,
    list_admin_invitations_service,
    revoke_admin_invitation_service,
)
from backend.app.services.email_service import (
    EmailNotificationOut,
    EmailReturnConversationOut,
    list_admin_return_conversations,
    retry_email_notification_service,
)
from backend.app.services.imap_reply_watcher import sync_gmail_inbound_replies

admin_router = APIRouter(prefix="/api/admin", tags=["Admin Dashboard"])
support_router = APIRouter(prefix="/api/support", tags=["Human Support Handoff"])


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
        escalated_reason=payload.escalated_reason,
    )


@admin_router.get(
    "/analytics",
    response_model=AdminAnalyticsOut,
    dependencies=[Depends(require_admin_user)],
    summary="Get live operational & AI analytics",
)
def admin_analytics_endpoint(db: Session = Depends(get_db)) -> AdminAnalyticsOut:
    return get_admin_analytics(db)


@admin_router.get(
    "/analytics/daily",
    response_model=DailyAnalyticsReportOut,
    dependencies=[Depends(require_admin_user)],
    summary="Get daily breakdown of chats, orders, returns, handoffs, and actual Gemini AI cost",
)
def admin_daily_analytics_endpoint(
    days: int = Query(default=14, ge=1, le=90),
    db: Session = Depends(get_db),
) -> DailyAnalyticsReportOut:
    return get_admin_daily_analytics(db, days=days)


@admin_router.get(
    "/tool-logs",
    response_model=list[ToolExecutionLogOut],
    dependencies=[Depends(require_admin_user)],
    summary="Inspect detailed PII-masked AI tool execution logs (input JSON, output JSON, status, timestamp)",
)
def admin_tool_logs_endpoint(
    tool_name: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    db: Session = Depends(get_db),
) -> list[ToolExecutionLogOut]:
    return list_admin_tool_logs(db, tool_name=tool_name, limit=limit)


@admin_router.get(
    "/orders",
    response_model=list[AdminOrderOut],
    dependencies=[Depends(require_admin_user)],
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
    dependencies=[Depends(require_admin_user)],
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
    dependencies=[Depends(require_admin_user)],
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
    dependencies=[Depends(require_admin_user)],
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
    dependencies=[Depends(require_admin_user)],
    summary="Monitor AI shopping assistant conversations",
)
def admin_chats_endpoint(db: Session = Depends(get_db)) -> list[ChatLogOut]:
    return list_admin_chat_logs(db)


@admin_router.get(
    "/support-tickets",
    response_model=list[SupportTicketOut],
    dependencies=[Depends(require_admin_user)],
    summary="List human support handoff tickets",
)
def admin_support_tickets_endpoint(
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[SupportTicketOut]:
    return list_admin_support_tickets(db, status=status)


@admin_router.get(
    "/support-tickets/{ticket_id}",
    response_model=SupportTicketDetailOut,
    dependencies=[Depends(require_admin_user)],
    summary="Open a support ticket with its short chat summary and full conversation history",
)
def admin_support_ticket_detail_endpoint(
    ticket_id: int,
    db: Session = Depends(get_db),
) -> SupportTicketDetailOut:
    return get_admin_support_ticket_detail(db, ticket_id=ticket_id)


@admin_router.post(
    "/support-tickets/{ticket_id}/reply",
    response_model=AdminTicketReplyOut,
    summary="Reply to a customer directly from the Admin Support Queue into their live chat",
)
def admin_reply_support_ticket_endpoint(
    ticket_id: int,
    payload: AdminTicketReplyRequest,
    db: Session = Depends(get_db),
    current_admin: Customer = Depends(require_admin_user),
) -> AdminTicketReplyOut:
    return admin_reply_to_support_ticket(
        db,
        ticket_id=ticket_id,
        admin_user=current_admin,
        message=payload.message,
        resolve_ticket=payload.resolve_ticket,
    )


@admin_router.patch(
    "/support-tickets/{ticket_id}",
    response_model=SupportTicketOut,
    dependencies=[Depends(require_admin_user)],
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
    dependencies=[Depends(require_admin_user)],
    summary="Audit log of automated customer emails",
)
def admin_notifications_endpoint(db: Session = Depends(get_db)) -> list[EmailNotificationOut]:
    return list_all_notifications_admin(db)


@admin_router.post(
    "/notifications/{notification_id}/retry",
    response_model=EmailNotificationOut,
    dependencies=[Depends(require_admin_user)],
    summary="Safely retry a FAILED or simulated email notification",
)
def admin_retry_notification_endpoint(
    notification_id: int,
    db: Session = Depends(get_db),
) -> EmailNotificationOut:
    return retry_email_notification_service(db, notification_id=notification_id)


@admin_router.post(
    "/emails/sync-inbox",
    dependencies=[Depends(require_admin_user)],
    summary="Poll Gmail inbox via IMAP for customer RETURN email replies immediately",
)
def admin_sync_gmail_inbox_endpoint(db: Session = Depends(get_db)) -> dict:
    return sync_gmail_inbound_replies(db)


@admin_router.get(
    "/emails/return-conversations",
    response_model=list[EmailReturnConversationOut],
    dependencies=[Depends(require_admin_user)],
    summary="List active and completed two-step email return conversations",
)
def admin_return_conversations_endpoint(db: Session = Depends(get_db)) -> list[EmailReturnConversationOut]:
    return list_admin_return_conversations(db)


# ==============================================================================
# Admin Invitation Code Management (Authenticated ADMINs Only)
# ==============================================================================
@admin_router.get(
    "/invitations",
    response_model=list[InvitationCodeOut],
    dependencies=[Depends(require_admin_user)],
    summary="List admin invitation codes (hashes/secrets never returned)",
)
def list_invitations_endpoint(db: Session = Depends(get_db)) -> list[InvitationCodeOut]:
    return list_admin_invitations_service(db)


@admin_router.post(
    "/invitations",
    response_model=CreatedInvitationOut,
    status_code=201,
    summary="Generate a new revocable admin invitation code",
)
def create_invitation_endpoint(
    payload: CreateInvitationRequest,
    db: Session = Depends(get_db),
    current_admin: Customer = Depends(require_admin_user),
) -> CreatedInvitationOut:
    return create_admin_invitation_service(
        db,
        created_by_id=current_admin.customer_id,
        label=payload.label,
        max_uses=payload.max_uses,
        expires_in_days=payload.expires_in_days,
    )


@admin_router.post(
    "/invitations/{invite_id}/revoke",
    response_model=InvitationCodeOut,
    dependencies=[Depends(require_admin_user)],
    summary="Immediately revoke an admin invitation code",
)
def revoke_invitation_endpoint(
    invite_id: int,
    db: Session = Depends(get_db),
) -> InvitationCodeOut:
    return revoke_admin_invitation_service(db, invite_id=invite_id)
