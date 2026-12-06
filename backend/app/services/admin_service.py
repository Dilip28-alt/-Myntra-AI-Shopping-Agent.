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
import re
import uuid
from typing import Any

logger = logging.getLogger(__name__)

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.models import (
    VALID_ESCALATION_REASONS,
    VALID_ORDER_STATUSES,
    VALID_RETURN_STATUSES,
    VALID_TICKET_PRIORITIES,
    VALID_TICKET_STATUSES,
    ChatLog,
    ChatMessage,
    ChatSession,
    Customer,
    EmailNotification,
    Order,
    OrderItem,
    ReturnRequest,
    SupportTicket,
)
from backend.app.schemas.chat import ChatMessageOut, ChatSessionHistoryOut
from backend.app.services.email_service import (
    EmailNotificationOut,
    record_and_send_email,
    send_shipping_update_email,
)
from backend.app.utils.exceptions import AccessDeniedError, NotFoundError, ValidationError
from backend.app.utils.security import mask_pii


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
    conversation_summary: str | None = None
    escalated_reason: str = "CUSTOMER_REQUEST"
    priority: str
    status: str
    assigned_agent: str | None = None
    resolution_notes: str | None = None
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class SupportTicketDetailOut(BaseModel):
    ticket: SupportTicketOut
    messages: list[ChatMessageOut] = Field(default_factory=list)


class AdminTicketReplyRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    resolve_ticket: bool = False


class AdminTicketReplyOut(BaseModel):
    ticket: SupportTicketOut
    reply_message: ChatMessageOut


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
    escalated_reason: str = Field(default="MANUAL_BUTTON")


class UpdateOrderStatusRequest(BaseModel):
    status: str = Field(..., min_length=3, max_length=30)


class UpdateReturnStatusRequest(BaseModel):
    status: str = Field(..., min_length=3, max_length=30)


class UpdateSupportTicketRequest(BaseModel):
    status: str | None = None
    assigned_agent: str | None = Field(default=None, max_length=120)
    resolution_notes: str | None = Field(default=None, max_length=1000)


_ORDER_MENTION_RE = re.compile(r"(?:order\s*#?|#)(\d+)\b", re.IGNORECASE)


def ensure_chat_session(
    db: Session,
    *,
    customer_id: int,
    session_id: str | None = None,
    status: str = "ACTIVE",
) -> ChatSession:
    """Create or fetch a persistent ChatSession strictly owned by `customer_id`."""
    sid = (session_id or "").strip() or uuid.uuid4().hex
    existing = db.get(ChatSession, sid)
    if existing is not None:
        if existing.customer_id != customer_id:
            # Never reuse another customer's session ID
            sid = uuid.uuid4().hex
            existing = None
        else:
            existing.updated_at = datetime.now(timezone.utc)
            return existing

    chat_session = ChatSession(
        session_id=sid,
        customer_id=customer_id,
        status=status,
    )
    db.add(chat_session)
    db.flush()
    return chat_session


def append_chat_message(
    db: Session,
    *,
    customer_id: int,
    session_id: str,
    sender_role: str,
    message_text: str,
    sender_name: str | None = None,
    ticket_id: int | None = None,
    commit: bool = True,
) -> ChatMessage:
    """Persist a single CUSTOMER, AI, or HUMAN_AGENT message into PostgreSQL."""
    chat_session = ensure_chat_session(db, customer_id=customer_id, session_id=session_id)
    msg = ChatMessage(
        session_id=chat_session.session_id,
        customer_id=customer_id,
        ticket_id=ticket_id,
        sender_role=sender_role,
        sender_name=sender_name,
        message_text=message_text,
    )
    db.add(msg)
    chat_session.updated_at = datetime.now(timezone.utc)
    if commit:
        db.commit()
        db.refresh(msg)
    else:
        db.flush()
    return msg


def build_conversation_summary(
    db: Session,
    *,
    customer_id: int,
    session_id: str | None,
    fallback_issue: str,
    order_id: int | None = None,
) -> str:
    """
    Generate a concise, human-friendly summary of the customer's chat so support
    agents immediately see the context when opening a ticket from the queue.
    """
    customer_msgs: list[str] = []
    ai_msgs: list[str] = []

    if session_id:
        rows = db.scalars(
            select(ChatMessage)
            .where(
                ChatMessage.customer_id == customer_id,
                ChatMessage.session_id == session_id,
            )
            .order_by(ChatMessage.created_at.asc(), ChatMessage.message_id.asc())
            .limit(20)
        ).all()
        for row in rows:
            cleaned = mask_pii(row.message_text.strip())
            if row.sender_role == "CUSTOMER":
                customer_msgs.append(cleaned)
            elif row.sender_role == "AI":
                ai_msgs.append(cleaned)

        # Fallback to ChatLog rows if no ChatMessage rows exist yet (legacy tests/sessions)
        if not customer_msgs:
            log_rows = db.scalars(
                select(ChatLog)
                .where(
                    ChatLog.customer_id == customer_id,
                    ChatLog.session_id == session_id,
                )
                .order_by(ChatLog.created_at.asc(), ChatLog.log_id.asc())
                .limit(10)
            ).all()
            for lr in log_rows:
                customer_msgs.append(mask_pii(lr.user_message.strip()))
                ai_msgs.append(mask_pii(lr.ai_reply.strip()))

    if not customer_msgs:
        return mask_pii(fallback_issue.strip())

    # Detect any order IDs referenced in the conversation
    mentioned_orders: list[str] = []
    if order_id:
        mentioned_orders.append(f"#{order_id}")
    for text in customer_msgs:
        for match in _ORDER_MENTION_RE.findall(text):
            tag = f"#{match}"
            if tag not in mentioned_orders:
                mentioned_orders.append(tag)

    recent_asks = [m[:140] + ("..." if len(m) > 140 else "") for m in customer_msgs[-3:]]
    parts = [f"Chat turns: {len(customer_msgs)} customer message(s)."]
    if mentioned_orders:
        parts.append(f"Orders referenced: {', '.join(mentioned_orders[:4])}.")
    parts.append(f"Recent customer messages: {' | '.join(recent_asks)}")
    if ai_msgs:
        last_ai = ai_msgs[-1][:140] + ("..." if len(ai_msgs[-1]) > 140 else "")
        parts.append(f"Last AI response: {last_ai}")
    return " ".join(parts)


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
    """Persist a PII-masked AI chat turn in PostgreSQL for Admin Chat Monitoring & Analytics."""
    entry = ChatLog(
        customer_id=customer_id,
        session_id=session_id,
        user_message=mask_pii(user_message),
        ai_reply=mask_pii(ai_reply),
        tools_called=",".join(tool_calls_made),
        escalated_to_human=escalated_to_human,
    )
    db.add(entry)
    db.commit()


def _serialize_ticket(
    db: Session,
    ticket: SupportTicket,
    *,
    customer_name: str = "",
    customer_email: str = "",
) -> SupportTicketOut:
    msg_count = 0
    if ticket.session_id:
        msg_count = (
            db.scalar(
                select(func.count(ChatMessage.message_id)).where(
                    ChatMessage.session_id == ticket.session_id
                )
            )
            or 0
        )
    return SupportTicketOut(
        ticket_id=ticket.ticket_id,
        customer_id=ticket.customer_id,
        customer_name=customer_name,
        customer_email=customer_email,
        order_id=ticket.order_id,
        session_id=ticket.session_id,
        issue_summary=ticket.issue_summary,
        conversation_summary=ticket.conversation_summary or ticket.issue_summary,
        escalated_reason=ticket.escalated_reason or "CUSTOMER_REQUEST",
        priority=ticket.priority,
        status=ticket.status,
        assigned_agent=ticket.assigned_agent,
        resolution_notes=ticket.resolution_notes,
        message_count=msg_count,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


def create_support_ticket_service(
    db: Session,
    *,
    customer_id: int,
    issue_summary: str,
    order_id: int | None = None,
    session_id: str | None = None,
    priority: str = "MEDIUM",
    escalated_reason: str = "CUSTOMER_REQUEST",
) -> SupportTicketOut:
    """Create a human support handoff ticket with an auto-generated chat summary."""
    clean_issue = issue_summary.strip()
    if len(clean_issue) < 5:
        raise ValidationError("Please describe your issue in at least 5 characters.")

    norm_priority = priority.strip().upper()
    if norm_priority not in VALID_TICKET_PRIORITIES:
        norm_priority = "MEDIUM"

    norm_reason = (escalated_reason or "CUSTOMER_REQUEST").strip().upper()
    if norm_reason not in VALID_ESCALATION_REASONS:
        norm_reason = "CUSTOMER_REQUEST"

    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer {customer_id} not found.")

    if order_id is not None:
        order = db.get(Order, order_id)
        if order is None:
            raise NotFoundError(f"Order #{order_id} was not found.")
        if order.customer_id != customer_id:
            raise AccessDeniedError("You cannot open a support ticket for another customer's order.")

    # Ensure a persistent ChatSession exists so human agents can reply directly into the customer's chat
    chat_session = ensure_chat_session(
        db,
        customer_id=customer_id,
        session_id=session_id,
        status="ESCALATED",
    )
    chat_session.status = "ESCALATED"
    resolved_session_id = chat_session.session_id

    conversation_summary = build_conversation_summary(
        db,
        customer_id=customer_id,
        session_id=resolved_session_id,
        fallback_issue=clean_issue,
        order_id=order_id,
    )

    ticket = SupportTicket(
        customer_id=customer_id,
        order_id=order_id,
        session_id=resolved_session_id,
        issue_summary=clean_issue,
        conversation_summary=conversation_summary,
        escalated_reason=norm_reason,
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

    return _serialize_ticket(
        db,
        ticket,
        customer_name=customer.name,
        customer_email=customer.email,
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

    # Phase 3 & 4: Only send shipping/delivery/cancellation email on an actual transition,
    # isolated after commit so an email failure never breaks admin order management.
    if previous_status != norm and order.customer is not None:
        if norm in ("SHIPPED", "DELIVERED"):
            try:
                send_shipping_update_email(db, order=order, customer=order.customer)
            except Exception:
                logger.exception(
                    "Order #%s status updated to %s, but shipping/delivery email failed.",
                    order.order_id,
                    norm,
                )
                db.rollback()
        elif norm == "CANCELLED":
            try:
                from backend.app.services.email_service import send_order_cancelled_email

                send_order_cancelled_email(db, order=order, customer=order.customer)
            except Exception:
                logger.exception(
                    "Order #%s status updated to CANCELLED, but cancellation email failed.",
                    order.order_id,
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
            user_message=mask_pii(log.user_message),
            ai_reply=mask_pii(log.ai_reply),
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
        _serialize_ticket(db, t, customer_name=name, customer_email=email)
        for t, name, email in rows
    ]


def get_admin_support_ticket_detail(db: Session, *, ticket_id: int) -> SupportTicketDetailOut:
    """Return a support ticket with its short conversation summary and full chat history."""
    ticket = db.get(SupportTicket, ticket_id)
    if ticket is None:
        raise NotFoundError(f"Support ticket #{ticket_id} was not found.")

    cust = db.get(Customer, ticket.customer_id)
    messages: list[ChatMessageOut] = []
    if ticket.session_id:
        rows = db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == ticket.session_id)
            .order_by(ChatMessage.created_at.asc(), ChatMessage.message_id.asc())
        ).all()
        messages = [
            ChatMessageOut(
                message_id=m.message_id,
                session_id=m.session_id,
                customer_id=m.customer_id,
                ticket_id=m.ticket_id,
                sender_role=m.sender_role,
                sender_name=m.sender_name,
                message_text=mask_pii(m.message_text) if m.sender_role != "HUMAN_AGENT" else m.message_text,
                created_at=m.created_at,
            )
            for m in rows
        ]

    return SupportTicketDetailOut(
        ticket=_serialize_ticket(
            db,
            ticket,
            customer_name=cust.name if cust else "",
            customer_email=cust.email if cust else "",
        ),
        messages=messages,
    )


def admin_reply_to_support_ticket(
    db: Session,
    *,
    ticket_id: int,
    admin_user: Customer,
    message: str,
    resolve_ticket: bool = False,
) -> AdminTicketReplyOut:
    """
    Send a live human support agent reply from the Admin Dashboard directly into
    the customer's persistent chat session so the customer sees it in their chat UI.
    """
    clean_message = message.strip()
    if not clean_message:
        raise ValidationError("Reply message cannot be empty.")

    ticket = db.get(SupportTicket, ticket_id)
    if ticket is None:
        raise NotFoundError(f"Support ticket #{ticket_id} was not found.")

    chat_session = ensure_chat_session(
        db,
        customer_id=ticket.customer_id,
        session_id=ticket.session_id,
        status="RESOLVED" if resolve_ticket else "ESCALATED",
    )
    ticket.session_id = chat_session.session_id

    reply_msg = append_chat_message(
        db,
        customer_id=ticket.customer_id,
        session_id=chat_session.session_id,
        sender_role="HUMAN_AGENT",
        sender_name=f"{admin_user.name} (Human Support)",
        message_text=clean_message,
        ticket_id=ticket.ticket_id,
        commit=False,
    )

    if not ticket.assigned_agent:
        ticket.assigned_agent = admin_user.name
    if resolve_ticket:
        ticket.status = "RESOLVED"
        chat_session.status = "RESOLVED"
    elif ticket.status == "OPEN":
        ticket.status = "IN_PROGRESS"
    ticket.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(ticket)
    db.refresh(reply_msg)

    cust = db.get(Customer, ticket.customer_id)
    return AdminTicketReplyOut(
        ticket=_serialize_ticket(
            db,
            ticket,
            customer_name=cust.name if cust else "",
            customer_email=cust.email if cust else "",
        ),
        reply_message=ChatMessageOut.model_validate(reply_msg),
    )


def get_customer_session_history(
    db: Session,
    *,
    customer_id: int,
    session_id: str | None = None,
) -> ChatSessionHistoryOut | None:
    """
    Return the authenticated customer's persistent chat history (including live
    HUMAN_AGENT replies) while strictly preventing cross-customer access.
    """
    if session_id:
        chat_session = db.get(ChatSession, session_id)
        if chat_session is None:
            raise NotFoundError(f"Chat session '{session_id}' was not found.")
        if chat_session.customer_id != customer_id:
            raise AccessDeniedError("You do not have permission to view this chat session.")
    else:
        chat_session = db.scalar(
            select(ChatSession)
            .where(ChatSession.customer_id == customer_id)
            .order_by(ChatSession.updated_at.desc())
            .limit(1)
        )
        if chat_session is None:
            return None

    rows = db.scalars(
        select(ChatMessage)
        .where(
            ChatMessage.session_id == chat_session.session_id,
            ChatMessage.customer_id == customer_id,
        )
        .order_by(ChatMessage.created_at.asc(), ChatMessage.message_id.asc())
    ).all()

    latest_ticket = db.scalar(
        select(SupportTicket)
        .where(
            SupportTicket.customer_id == customer_id,
            SupportTicket.session_id == chat_session.session_id,
        )
        .order_by(SupportTicket.created_at.desc(), SupportTicket.ticket_id.desc())
        .limit(1)
    )
    active_ticket_dict = None
    if latest_ticket is not None:
        active_ticket_dict = {
            "ticket_id": latest_ticket.ticket_id,
            "status": latest_ticket.status,
            "priority": latest_ticket.priority,
            "assigned_agent": latest_ticket.assigned_agent,
            "issue_summary": latest_ticket.issue_summary,
            "conversation_summary": latest_ticket.conversation_summary,
            "updated_at": latest_ticket.updated_at.isoformat() if latest_ticket.updated_at else None,
        }

    return ChatSessionHistoryOut(
        session_id=chat_session.session_id,
        status=chat_session.status,
        messages=[ChatMessageOut.model_validate(m) for m in rows],
        active_ticket=active_ticket_dict,
    )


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
        if ticket.session_id:
            sess = db.get(ChatSession, ticket.session_id)
            if sess is not None:
                sess.status = "RESOLVED" if norm == "RESOLVED" else "ESCALATED"

    if assigned_agent is not None:
        ticket.assigned_agent = assigned_agent.strip() or None

    if resolution_notes is not None:
        ticket.resolution_notes = resolution_notes.strip() or None

    ticket.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(ticket)

    cust = db.get(Customer, ticket.customer_id)
    return _serialize_ticket(
        db,
        ticket,
        customer_name=cust.name if cust else "",
        customer_email=cust.email if cust else "",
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
