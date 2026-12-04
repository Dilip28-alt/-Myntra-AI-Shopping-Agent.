"""
Day 6 Automated Tests — Admin Dashboard APIs, Chat Monitoring & Human Support Handoff.

Covers:
1. Admin authentication gate (`X-Admin-Key` required — missing/wrong key returns 403).
2. Admin order status progression (`CONFIRMED` -> `SHIPPED` -> `DELIVERED`) automatically
   sets `delivered_at` and logs `SHIPPING_UPDATE` + `DELIVERY_UPDATE` emails.
3. Admin return tracking (`REQUESTED` -> `APPROVED` -> `REFUNDED` updates order status to `RETURNED`).
4. Persistent AI Chat Monitoring (`chat_logs`) & Admin Analytics KPI endpoint.
5. Human Support Handoff queue (`POST /api/support/handoff` -> `GET/PATCH /api/admin/support-tickets`)
   including ownership check blocking escalation of another customer's order.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.app.config import get_settings
from backend.app.database import create_session
from backend.app.main import app
from backend.app.models import (
    ChatLog,
    Customer,
    EmailNotification,
    Order,
    OrderItem,
    Product,
    ReturnRequest,
    SupportTicket,
)
from backend.app.services.admin_service import log_chat_turn
from tests.auth_helpers import issue_bearer_headers_for_customer, temporary_admin_headers

client = TestClient(app)


def test_admin_endpoints_reject_missing_or_invalid_key() -> None:
    """Unauthenticated and CUSTOMER requests to /api/admin/* must fail with 401/403."""
    assert client.get("/api/admin/analytics").status_code == 401
    assert client.get("/api/admin/orders", headers={"Authorization": "Bearer invalid-token"}).status_code == 401
    assert client.get("/api/admin/support-tickets", headers=issue_bearer_headers_for_customer(1)).status_code == 403


def test_admin_order_shipping_and_return_lifecycle_with_emails() -> None:
    """Admin updating order to SHIPPED/DELIVERED triggers automated emails; REFUNDED marks order RETURNED."""
    now = datetime.now(timezone.utc)
    with create_session() as db:
        customer = db.get(Customer, 1)
        product = db.scalar(select(Product).limit(1))
        assert customer is not None and product is not None

        order = Order(
            customer_id=1,
            status="CONFIRMED",
            total=Decimal(product.price),
            delivery_address=customer.delivery_address,
            created_at=now - timedelta(days=1),
            delivered_at=None,
        )
        db.add(order)
        db.flush()
        db.add(
            OrderItem(
                order_id=order.order_id,
                product_id=product.product_id,
                size="40",
                quantity=1,
                price=Decimal(product.price),
            )
        )
        db.commit()
        order_id = order.order_id

    try:
        with temporary_admin_headers() as admin_headers:
            # 1. Advance order CONFIRMED -> SHIPPED (triggers SHIPPING_UPDATE email)
            r_ship = client.patch(
                f"/api/admin/orders/{order_id}/status",
                headers=admin_headers,
                json={"status": "SHIPPED"},
            )
            assert r_ship.status_code == 200, r_ship.text
            assert r_ship.json()["status"] == "SHIPPED"

            # 2. Advance order SHIPPED -> DELIVERED (sets delivered_at & triggers DELIVERY_UPDATE email)
            r_deliv = client.patch(
                f"/api/admin/orders/{order_id}/status",
                headers=admin_headers,
                json={"status": "DELIVERED"},
            )
            assert r_deliv.status_code == 200
            assert r_deliv.json()["delivered_at"] is not None

            # Verify both automated emails were logged
            with create_session() as db:
                events = set(
                    db.scalars(
                        select(EmailNotification.event_type).where(EmailNotification.order_id == order_id)
                    ).all()
                )
                assert {"SHIPPING_UPDATE", "DELIVERY_UPDATE"}.issubset(events)

            # 3. Customer creates return, Admin approves -> refunds
            ret_resp = client.post(
                f"/api/orders/{order_id}/return",
                headers=issue_bearer_headers_for_customer(1),
                json={"reason": "Received slightly tighter fit than expected"},
            )
            assert ret_resp.status_code == 200, ret_resp.text
            return_id = ret_resp.json()["return_id"]

            r_ref = client.patch(
                f"/api/admin/returns/{return_id}/status",
                headers=admin_headers,
                json={"status": "REFUNDED"},
            )
            assert r_ref.status_code == 200
            assert r_ref.json()["status"] == "REFUNDED"

            with create_session() as db:
                assert db.get(Order, order_id).status == "RETURNED"
    finally:
        with create_session() as db:
            db.execute(delete(EmailNotification).where(EmailNotification.order_id == order_id))
            db.execute(delete(ReturnRequest).where(ReturnRequest.order_id == order_id))
            db.execute(delete(OrderItem).where(OrderItem.order_id == order_id))
            db.execute(delete(Order).where(Order.order_id == order_id))
            db.commit()


def test_chat_monitoring_analytics_and_human_support_handoff() -> None:
    """Verify chat log monitoring, support ticket creation, ownership check, and admin resolution."""
    session_id = "day6-monitor-session"
    created_ticket_id = None

    try:
        with create_session() as db:
            log_chat_turn(
                db,
                customer_id=1,
                session_id=session_id,
                user_message="I need a human agent for my damaged shirt.",
                ai_reply="Connecting you to a human specialist right away.",
                tool_calls_made=["request_human_support"],
                escalated_to_human=True,
            )

        cust_headers = issue_bearer_headers_for_customer(1)
        # 1. Customer #1 creates a human support handoff ticket
        t_resp = client.post(
            "/api/support/handoff",
            headers=cust_headers,
            json={
                "issue_summary": "Package arrived with a torn sleeve, need urgent replacement.",
                "session_id": session_id,
                "priority": "HIGH",
            },
        )
        assert t_resp.status_code == 200, t_resp.text
        created_ticket_id = t_resp.json()["ticket_id"]
        assert t_resp.json()["status"] == "OPEN"

        # 2. Customer #1 cannot open a support ticket referencing Customer #2's order -> 403
        with create_session() as db:
            other_order = db.scalar(select(Order).where(Order.customer_id != 1).limit(1))
            assert other_order is not None
            other_order_id = other_order.order_id

        bad_ticket = client.post(
            "/api/support/handoff",
            headers=cust_headers,
            json={
                "issue_summary": "Trying to escalate someone else's order.",
                "order_id": other_order_id,
            },
        )
        assert bad_ticket.status_code == 403

        # 3. Admin views chat monitor, analytics, and resolves the support ticket
        with temporary_admin_headers() as admin_headers:
            chats = client.get("/api/admin/chats", headers=admin_headers)
            assert chats.status_code == 200
            assert any(c["session_id"] == session_id and c["escalated_to_human"] for c in chats.json())

            analytics = client.get("/api/admin/analytics", headers=admin_headers)
            assert analytics.status_code == 200
            assert analytics.json()["total_orders"] >= 40
            assert analytics.json()["total_chat_turns"] >= 1

            resolved = client.patch(
                f"/api/admin/support-tickets/{created_ticket_id}",
                headers=admin_headers,
                json={
                    "status": "RESOLVED",
                    "assigned_agent": "Meera (Senior Support)",
                    "resolution_notes": "Issued instant replacement shipment.",
                },
            )
            assert resolved.status_code == 200
            assert resolved.json()["status"] == "RESOLVED"
            assert resolved.json()["assigned_agent"] == "Meera (Senior Support)"
    finally:
        with create_session() as db:
            db.execute(delete(ChatLog).where(ChatLog.session_id == session_id))
            if created_ticket_id is not None:
                db.execute(
                    delete(EmailNotification).where(
                        EmailNotification.customer_id == 1,
                        EmailNotification.subject == f"Human Support Ticket #{created_ticket_id} Opened",
                    )
                )
                db.execute(delete(SupportTicket).where(SupportTicket.ticket_id == created_ticket_id))
            db.commit()
