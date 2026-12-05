"""
Day 6 Admin Operations, Chat Monitoring, Analytics, and Human Support Handoff Service.

Capabilities:
- Order management across all customers (list + update status with automated
  Day 5 shipping/delivery email notifications).
- Return tracking & status progression (`REQUESTED` -> `APPROVED` -> `PICKED_UP` -> `REFUNDED` / `REJECTED`).
- Persistent AI chat monitoring (`chat_logs`) & KPI analytics summary.
- Human support handoff queue (`support_tickets`) with creation, assignment, and resolution.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import logging
from typing import Any

logger = logging.getLogger(__name__)

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.models import (
    VALID_ORDER_STATUSES,
    VALID_RETURN_STATUSES,
    VALID_TICKET_PRIORITIES,
    VALID_TICKET_STATUSES,
    ChatLog,
    Customer,
    EmailNotification,
    Order,
    OrderItem,
    ReturnRequest,
    SupportTicket,
)
from backend.app.services.email_service import (
    EmailNotificationOut,
    record_and_send_email,
    send_shipping_update_email,
)
from backend.app.utils.exceptions import AccessDeniedError, NotFoundError, ValidationError


class AdminOrderOut(BaseModel):
    order_id: int
    customer_id: int
    customer_name: str
    customer_email: str
    status: str
    total: Decimal
    delivery_address: str
    item_count: int
    created_at: datetime
    delivered_at: datetime | None = None


class AdminReturnOut(BaseModel):
    return_id: int
    order_id: int
    customer_id: int
    customer_name: str
    customer_email: str
    order_total: Decimal
    reason: str
    status: str
    created_at: datetime


class ChatLogOut(BaseModel):
    log_id: int
    customer_id: int
    customer_name: str
    session_id: str
    user_message: str
    ai_reply: str
    tools_called: list[str]
    escalated_to_human: bool
    created_at: datetime


class SupportTicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticket_id: int
    customer_id: int
    customer_name: str = ""
    customer_email: str = ""
    order_id: int | None = None
    session_id: str | None = None
    issue_summary: str
    priority: str
    status: str
    assigned_agent: str | None = None
    resolution_notes: str | None = None
    created_at: datetime
    updated_at: datetime


class AdminAnalyticsOut(BaseModel):
    total_orders: int
    total_revenue: Decimal
    orders_by_status: dict[str, int]
    total_returns: int
    open_returns: int
    total_chat_turns: int
    escalated_chats: int
    open_support_tickets: int
    total_emails_sent: int
    top_tools_called: list[dict[str, Any]]


class CreateSupportHandoffRequest(BaseModel):
    issue_summary: str = Field(..., min_length=5, max_length=1000)
    order_id: int | None = Field(default=None, gt=0)
    session_id: str | None = Field(default=None, max_length=100)
    priority: str = Field(default="MEDIUM")


class UpdateOrderStatusRequest(BaseModel):
    status: str = Field(..., min_length=3, max_length=30)


class UpdateReturnStatusRequest(BaseModel):
    status: str = Field(..., min_length=3, max_length=30)


class UpdateSupportTicketRequest(BaseModel):
    status: str | None = None
    assigned_agent: str | None = Field(default=None, max_length=120)
    resolution_notes: str | None = Field(default=None, max_length=1000)


def log_chat_turn(
    db: Session,
    *,
    customer_id: int,
    session_id: str,
    user_message: str,
    ai_reply: str,
    tool_calls_made: list[str],
    escalated_to_human: bool = False,
) -> None:
    """Persist an AI chat turn in PostgreSQL for Admin Chat Monitoring & Analytics."""
    entry = ChatLog(
        customer_id=customer_id,
        session_id=session_id,
        user_message=user_message,
        ai_reply=ai_reply,
        tools_called=",".join(tool_calls_made),
        escalated_to_human=escalated_to_human,
    )
    db.add(entry)
    db.commit()


def create_support_ticket_service(
    db: Session,
    *,
    customer_id: int,
    issue_summary: str,
    order_id: int | None = None,
    session_id: str | None = None,
    priority: str = "MEDIUM",
) -> SupportTicketOut:
    """Create a human support handoff ticket for an authenticated customer."""
    clean_issue = issue_summary.strip()
    if len(clean_issue) < 5:
        raise ValidationError("Please describe your issue in at least 5 characters.")

    norm_priority = priority.strip().upper()
    if norm_priority not in VALID_TICKET_PRIORITIES:
        norm_priority = "MEDIUM"

    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer {customer_id} not found.")

    if order_id is not None:
        order = db.get(Order, order_id)
        if order is None:
            raise NotFoundError(f"Order #{order_id} was not found.")
        if order.customer_id != customer_id:
            raise AccessDeniedError("You cannot open a support ticket for another customer's order.")

    ticket = SupportTicket(
        customer_id=customer_id,
        order_id=order_id,
        session_id=session_id,
        issue_summary=clean_issue,
        priority=norm_priority,
        status="OPEN",
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)

    try:
        from backend.app.utils.email_templates import render_support_handoff_email

        rendered = render_support_handoff_email(
            customer=customer,
            ticket_id=ticket.ticket_id,
            priority=ticket.priority,
            issue_summary=ticket.issue_summary,
        )
        record_and_send_email(
            db,
            customer_id=customer.customer_id,
            recipient_email=customer.email,
            event_type="SUPPORT_HANDOFF",
            subject=rendered.subject,
            body=rendered.text_body,
            html_body=rendered.html_body,
            order_id=order_id,
            idempotency_key=f"support_handoff:{ticket.ticket_id}",
            commit=True,
        )
    except Exception:
        logger.exception("Support ticket #%s created, but email notification failed.", ticket.ticket_id)
        db.rollback()

    return SupportTicketOut(
        ticket_id=ticket.ticket_id,
        customer_id=ticket.customer_id,
        customer_name=customer.name,
        customer_email=customer.email,
        order_id=ticket.order_id,
        session_id=ticket.session_id,
        issue_summary=ticket.issue_summary,
        priority=ticket.priority,
        status=ticket.status,
        assigned_agent=ticket.assigned_agent,
        resolution_notes=ticket.resolution_notes,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


def list_admin_orders(db: Session, *, status: str | None = None, limit: int = 100) -> list[AdminOrderOut]:
    stmt = (
        select(Order)
        .options(selectinload(Order.customer), selectinload(Order.items))
        .order_by(Order.created_at.desc(), Order.order_id.desc())
        .limit(limit)
    )
    if status:
        stmt = stmt.where(Order.status == status.strip().upper())

    orders = db.scalars(stmt).all()
    return [
        AdminOrderOut(
            order_id=o.order_id,
            customer_id=o.customer_id,
            customer_name=o.customer.name if o.customer else f"Customer #{o.customer_id}",
            customer_email=o.customer.email if o.customer else "",
            status=o.status,
            total=Decimal(o.total),
            delivery_address=o.delivery_address,
            item_count=sum(i.quantity for i in o.items),
            created_at=o.created_at,
            delivered_at=o.delivered_at,
        )
        for o in orders
    ]


def admin_update_order_status(db: Session, *, order_id: int, new_status: str) -> AdminOrderOut:
    """
    Update an order's lifecycle status and trigger shipping/delivery emails ONLY
    when the order genuinely transitions INTO `SHIPPED` or `DELIVERED`.
    """
    norm = new_status.strip().upper()
    if norm not in VALID_ORDER_STATUSES:
        raise ValidationError(f"Invalid order status '{new_status}'. Allowed: {', '.join(VALID_ORDER_STATUSES)}")

    order = db.scalar(
        select(Order)
        .options(
            selectinload(Order.customer),
            selectinload(Order.items).selectinload(OrderItem.product),
        )
        .where(Order.order_id == order_id)
    )
    if order is None:
        raise NotFoundError(f"Order #{order_id} was not found.")

    previous_status = order.status
    order.status = norm
    if norm == "DELIVERED" and order.delivered_at is None:
        order.delivered_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(order)

    # Phase 3: Only send shipping/delivery email on an actual transition into SHIPPED/DELIVERED,
    # isolated after commit so an email failure never breaks admin order management.
    if previous_status != norm and norm in ("SHIPPED", "DELIVERED") and order.customer is not None:
        try:
            send_shipping_update_email(db, order=order, customer=order.customer)
        except Exception:
            logger.exception(
                "Order #%s status updated to %s, but shipping/delivery email failed.",
                order.order_id,
                norm,
            )
            db.rollback()

    return AdminOrderOut(
        order_id=order.order_id,
        customer_id=order.customer_id,
        customer_name=order.customer.name if order.customer else f"Customer #{order.customer_id}",
        customer_email=order.customer.email if order.customer else "",
        status=order.status,
        total=Decimal(order.total),
        delivery_address=order.delivery_address,
        item_count=sum(i.quantity for i in order.items),
        created_at=order.created_at,
        delivered_at=order.delivered_at,
    )


def list_admin_returns(db: Session, *, status: str | None = None, limit: int = 100) -> list[AdminReturnOut]:
    stmt = (
        select(ReturnRequest)
        .options(selectinload(ReturnRequest.order).selectinload(Order.customer))
        .order_by(ReturnRequest.created_at.desc(), ReturnRequest.return_id.desc())
        .limit(limit)
    )
    if status:
        stmt = stmt.where(ReturnRequest.status == status.strip().upper())

    returns = db.scalars(stmt).all()
    results: list[AdminReturnOut] = []
    for r in returns:
        order = r.order
        cust = order.customer if order else None
        results.append(
            AdminReturnOut(
                return_id=r.return_id,
                order_id=r.order_id,
                customer_id=order.customer_id if order else 0,
                customer_name=cust.name if cust else "Unknown",
                customer_email=cust.email if cust else "",
                order_total=Decimal(order.total) if order else Decimal("0.00"),
                reason=r.reason,
                status=r.status,
                created_at=r.created_at,
            )
        )
    return results


def admin_update_return_status(db: Session, *, return_id: int, new_status: str) -> AdminReturnOut:
    norm = new_status.strip().upper()
    if norm not in VALID_RETURN_STATUSES:
        raise ValidationError(f"Invalid return status '{new_status}'. Allowed: {', '.join(VALID_RETURN_STATUSES)}")

    ret = db.scalar(
        select(ReturnRequest)
        .options(selectinload(ReturnRequest.order).selectinload(Order.customer))
        .where(ReturnRequest.return_id == return_id)
    )
    if ret is None:
        raise NotFoundError(f"Return #{return_id} was not found.")

    ret.status = norm
    if norm == "REFUNDED" and ret.order is not None:
        ret.order.status = "RETURNED"

    db.commit()
    db.refresh(ret)

    order = ret.order
    cust = order.customer if order else None
    return AdminReturnOut(
        return_id=ret.return_id,
        order_id=ret.order_id,
        customer_id=order.customer_id if order else 0,
        customer_name=cust.name if cust else "Unknown",
        customer_email=cust.email if cust else "",
        order_total=Decimal(order.total) if order else Decimal("0.00"),
        reason=ret.reason,
        status=ret.status,
        created_at=ret.created_at,
    )


def list_admin_chat_logs(db: Session, *, limit: int = 50) -> list[ChatLogOut]:
    rows = db.execute(
        select(ChatLog, Customer.name)
        .join(Customer, ChatLog.customer_id == Customer.customer_id)
        .order_by(ChatLog.created_at.desc(), ChatLog.log_id.desc())
        .limit(limit)
    ).all()

    return [
        ChatLogOut(
            log_id=log.log_id,
            customer_id=log.customer_id,
            customer_name=name,
            session_id=log.session_id,
            user_message=log.user_message,
            ai_reply=log.ai_reply,
            tools_called=[t for t in log.tools_called.split(",") if t],
            escalated_to_human=log.escalated_to_human,
            created_at=log.created_at,
        )
        for log, name in rows
    ]


def list_admin_support_tickets(db: Session, *, status: str | None = None) -> list[SupportTicketOut]:
    stmt = (
        select(SupportTicket, Customer.name, Customer.email)
        .join(Customer, SupportTicket.customer_id == Customer.customer_id)
        .order_by(SupportTicket.created_at.desc(), SupportTicket.ticket_id.desc())
    )
    if status:
        stmt = stmt.where(SupportTicket.status == status.strip().upper())

    rows = db.execute(stmt).all()
    return [
        SupportTicketOut(
            ticket_id=t.ticket_id,
            customer_id=t.customer_id,
            customer_name=name,
            customer_email=email,
            order_id=t.order_id,
            session_id=t.session_id,
            issue_summary=t.issue_summary,
            priority=t.priority,
            status=t.status,
            assigned_agent=t.assigned_agent,
            resolution_notes=t.resolution_notes,
            created_at=t.created_at,
            updated_at=t.updated_at,
        )
        for t, name, email in rows
    ]


def admin_update_support_ticket(
    db: Session,
    *,
    ticket_id: int,
    status: str | None = None,
    assigned_agent: str | None = None,
    resolution_notes: str | None = None,
) -> SupportTicketOut:
    ticket = db.get(SupportTicket, ticket_id)
    if ticket is None:
        raise NotFoundError(f"Support ticket #{ticket_id} was not found.")

    if status is not None:
        norm = status.strip().upper()
        if norm not in VALID_TICKET_STATUSES:
            raise ValidationError(f"Invalid ticket status '{status}'. Allowed: {', '.join(VALID_TICKET_STATUSES)}")
        ticket.status = norm

    if assigned_agent is not None:
        ticket.assigned_agent = assigned_agent.strip() or None

    if resolution_notes is not None:
        ticket.resolution_notes = resolution_notes.strip() or None

    ticket.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(ticket)

    cust = db.get(Customer, ticket.customer_id)
    return SupportTicketOut(
        ticket_id=ticket.ticket_id,
        customer_id=ticket.customer_id,
        customer_name=cust.name if cust else "",
        customer_email=cust.email if cust else "",
        order_id=ticket.order_id,
        session_id=ticket.session_id,
        issue_summary=ticket.issue_summary,
        priority=ticket.priority,
        status=ticket.status,
        assigned_agent=ticket.assigned_agent,
        resolution_notes=ticket.resolution_notes,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


def get_admin_analytics(db: Session) -> AdminAnalyticsOut:
    """Compute live operational & AI analytics across PostgreSQL."""
    total_orders = db.scalar(select(func.count(Order.order_id))) or 0
    total_revenue = db.scalar(
        select(func.coalesce(func.sum(Order.total), 0)).where(Order.status != "CANCELLED")
    ) or Decimal("0.00")

    status_rows = db.execute(
        select(Order.status, func.count(Order.order_id)).group_by(Order.status)
    ).all()
    orders_by_status = {status: count for status, count in status_rows}

    total_returns = db.scalar(select(func.count(ReturnRequest.return_id))) or 0
    open_returns = (
        db.scalar(
            select(func.count(ReturnRequest.return_id)).where(
                ReturnRequest.status.in_(("REQUESTED", "APPROVED", "PICKED_UP"))
            )
        )
        or 0
    )

    total_chat_turns = db.scalar(select(func.count(ChatLog.log_id))) or 0
    escalated_chats = (
        db.scalar(select(func.count(ChatLog.log_id)).where(ChatLog.escalated_to_human.is_(True))) or 0
    )
    open_tickets = (
        db.scalar(
            select(func.count(SupportTicket.ticket_id)).where(
                SupportTicket.status.in_(("OPEN", "IN_PROGRESS"))
            )
        )
        or 0
    )
    total_emails = db.scalar(select(func.count(EmailNotification.notification_id))) or 0

    tool_counter: Counter[str] = Counter()
    for tool_csv in db.scalars(select(ChatLog.tools_called)).all():
        for name in (tool_csv or "").split(","):
            if name.strip():
                tool_counter[name.strip()] += 1

    top_tools = [{"tool": k, "count": v} for k, v in tool_counter.most_common(8)]

    return AdminAnalyticsOut(
        total_orders=total_orders,
        total_revenue=Decimal(str(total_revenue)),
        orders_by_status=orders_by_status,
        total_returns=total_returns,
        open_returns=open_returns,
        total_chat_turns=total_chat_turns,
        escalated_chats=escalated_chats,
        open_support_tickets=open_tickets,
        total_emails_sent=total_emails,
        top_tools_called=top_tools,
    )


def list_all_notifications_admin(db: Session, *, limit: int = 50) -> list[EmailNotificationOut]:
    rows = db.scalars(
        select(EmailNotification)
        .order_by(EmailNotification.created_at.desc(), EmailNotification.notification_id.desc())
        .limit(limit)
    ).all()
    return [EmailNotificationOut.model_validate(r) for r in rows]
