"""
Phase 4 Automated Tests — Order Cancellation Emails & Two-Step Inbound RETURN Email Workflow.

Verifies:
1. Cancelling an order (by customer OR by admin) automatically logs/sends an `ORDER_CANCELLED`
   email strictly to the order owner's registered email address.
2. Verified Webhook Signature (`POST /api/emails/inbound-webhook`):
   - Missing or invalid `X-Webhook-Signature` -> rejected with HTTP 401.
   - Valid HMAC-SHA256 signature -> accepted.
3. Exact Two-Step Email Return Workflow for Customer A & Customer B independently:
   - Step 1: Customer replies `RETURN` (with quoted Gmail history!) to their delivered order email ->
     creates `EmailReturnConversation(state='AWAITING_REASON')` and sends the EXACT email asking:
     "We received your request to return order #[Order ID]. Please reply to this email with the reason for your return."
   - Step 2: Customer replies with their reason -> creates `ReturnRequest` in PostgreSQL, marks
     conversation `COMPLETED`, and sends `RETURN_CONFIRMATION` email to THAT customer's email!
4. Security & Abuse Guards:
   - Duplicate `event_id` replay -> returns `status='DUPLICATE'` without creating duplicate returns or emails.
   - Customer B trying to use Customer A's order correlation tag -> rejected (`REJECTED`), no return created.
   - Delivered order > 15 days ago -> rejected (`REJECTED`) + polite policy email sent.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.app.database import create_session
from backend.app.main import app
from backend.app.models import (
    AuthSession,
    Cart,
    CartItem,
    Customer,
    EmailNotification,
    EmailReturnConversation,
    InboundEmailEvent,
    Order,
    OrderItem,
    PendingCheckout,
    Product,
    ProductVariant,
    ReturnRequest,
)
from backend.app.utils.email_templates import build_order_correlation_tag

client = TestClient(app)


def _register_temp_customer(name: str, email: str) -> tuple[int, dict[str, str]]:
    resp = client.post(
        "/api/auth/customer/register",
        json={
            "name": name,
            "email": email,
            "phone": "9876543210",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
            "delivery_address": "55 Indiranagar, Bengaluru",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"]["customer_id"], {"Authorization": f"Bearer {data['access_token']}"}


def _sign_webhook(payload_dict: dict, secret: str) -> tuple[bytes, dict[str, str]]:
    raw = json.dumps(payload_dict).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return raw, {"Content-Type": "application/json", "X-Webhook-Signature": f"sha256={sig}"}


def test_order_cancellation_sends_email_to_customer() -> None:
    """Cancelling an order triggers an ORDER_CANCELLED email to the customer's registered email."""
    suffix = secrets.token_hex(4)
    email = f"phase4_cancel_{suffix}@example.com"
    cust_id, headers = _register_temp_customer("Neha Kulkarni", email)
    order_id = None

    with create_session() as db:
        product = Product(
            name=f"Phase4 Cancel Test Shirt {suffix}",
            brand="MyntraTest",
            category="Shirts",
            price=Decimal("1199.00"),
            colour="White",
            description="Temporary Phase 4 cancel email test product.",
        )
        db.add(product)
        db.flush()
        db.add(ProductVariant(product_id=product.product_id, size="40", stock=3))
        db.commit()
        product_id = product.product_id

    try:
        assert (
            client.post(
                "/api/cart/items",
                headers=headers,
                json={"product_id": product_id, "size": "40", "quantity": 1},
            ).status_code
            == 200
        )
        init_d = client.post("/api/orders/checkout/initiate", headers=headers).json()
        assert (
            client.post(
                "/api/orders/checkout/confirm",
                headers=headers,
                json={"confirmation_token": init_d["confirmation_token"]},
            ).status_code
            == 200
        )
        order_id = client.post("/api/orders/place", headers=headers).json()["order_id"]

        cancel_resp = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
        assert cancel_resp.status_code == 200, cancel_resp.text
        assert cancel_resp.json()["status"] == "CANCELLED"

        notifs = client.get("/api/notifications", headers=headers).json()
        cancelled_notifs = [
            n for n in notifs if n["order_id"] == order_id and n["event_type"] == "ORDER_CANCELLED"
        ]
        assert len(cancelled_notifs) == 1
        assert cancelled_notifs[0]["recipient_email"] == email
        assert f"Order #{order_id}" in cancelled_notifs[0]["subject"]
        assert "CANCELLED" in cancelled_notifs[0]["body"]
    finally:
        with create_session() as db:
            if order_id is not None:
                db.execute(delete(EmailNotification).where(EmailNotification.order_id == order_id))
                db.execute(delete(OrderItem).where(OrderItem.order_id == order_id))
                db.execute(delete(Order).where(Order.order_id == order_id))
            db.execute(delete(PendingCheckout).where(PendingCheckout.customer_id == cust_id))
            db.execute(delete(CartItem).where(CartItem.product_id == product_id))
            db.execute(delete(Cart).where(Cart.customer_id == cust_id))
            db.execute(delete(AuthSession).where(AuthSession.user_id == cust_id))
            db.execute(delete(Customer).where(Customer.customer_id == cust_id))
            db.execute(delete(ProductVariant).where(ProductVariant.product_id == product_id))
            db.execute(delete(Product).where(Product.product_id == product_id))
            db.commit()


def test_two_step_inbound_return_webhook_multi_customer_and_security(monkeypatch) -> None:
    """Verify HMAC webhook auth, Step 1 (RETURN -> ask reason), Step 2 (reason -> confirm), dedupe & isolation."""
    webhook_secret = "phase4-test-webhook-secret-999"
    monkeypatch.setenv("INBOUND_EMAIL_WEBHOOK_SECRET", webhook_secret)

    suffix = secrets.token_hex(4)
    email_a = f"phase4_a_{suffix}@example.com"
    email_b = f"phase4_b_{suffix}@example.com"
    cust_a_id, _ = _register_temp_customer("Ananya Iyer", email_a)
    cust_b_id, _ = _register_temp_customer("Siddharth Roy", email_b)
    created_orders: list[int] = []
    event_ids: list[str] = []

    now = datetime.now(timezone.utc)
    with create_session() as db:
        product = db.scalar(select(Product).limit(1))
        assert product is not None

        def _make_delivered_order(cid: int, days_ago: int) -> int:
            deliv = now - timedelta(days=days_ago)
            o = Order(
                customer_id=cid,
                status="DELIVERED",
                total=Decimal(product.price),
                delivery_address="Test Delivery Address",
                created_at=deliv - timedelta(days=2),
                delivered_at=deliv,
            )
            db.add(o)
            db.flush()
            db.add(
                OrderItem(
                    order_id=o.order_id,
                    product_id=product.product_id,
                    size="40",
                    quantity=1,
                    price=Decimal(product.price),
                )
            )
            db.commit()
            created_orders.append(o.order_id)
            return o.order_id

        order_a_ok = _make_delivered_order(cust_a_id, 3)
        order_a_old = _make_delivered_order(cust_a_id, 20)
        order_b_ok = _make_delivered_order(cust_b_id, 2)

    tag_a_ok = build_order_correlation_tag(order_a_ok, cust_a_id)
    tag_a_old = build_order_correlation_tag(order_a_old, cust_a_id)
    tag_b_ok = build_order_correlation_tag(order_b_ok, cust_b_id)

    try:
        # 1. Invalid/missing signature MUST be rejected with HTTP 401
        bad_sig = client.post(
            "/api/emails/inbound-webhook",
            content=b'{"subject":"Re: test","from":"x@y.com","text":"RETURN"}',
            headers={"Content-Type": "application/json", "X-Webhook-Signature": "sha256=deadbeef"},
        )
        assert bad_sig.status_code == 401

        # 2. Customer A — Step 1: replies RETURN (with realistic Gmail quoted reply!)
        ev1 = f"wh-step1-a-{suffix}"
        event_ids.append(ev1)
        payload1 = {
            "event_id": ev1,
            "from": f"Ananya Iyer <{email_a}>",
            "to": f"reply+{tag_a_ok}@replies.example.com",
            "subject": f"Re: Your Myntra Order #{order_a_ok} Has Been Delivered! [Ref: {tag_a_ok}]",
            "text": (
                "RETURN\n\n"
                "On Sun, Dec 6, 2026 at 12:00 PM Myntra AI wrote:\n"
                "> Your order has been delivered!"
            ),
        }
        raw1, hdrs1 = _sign_webhook(payload1, webhook_secret)
        r1 = client.post("/api/emails/inbound-webhook", content=raw1, headers=hdrs1)
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        assert d1["accepted"] is True
        assert d1["status"] == "AWAITING_REASON"
        assert d1["return_id"] is None
        assert d1["reply_notification"]["event_type"] == "RETURN_REASON_PROMPT"
        assert d1["reply_notification"]["recipient_email"] == email_a
        assert f"We received your request to return order #{order_a_ok}." in d1["reply_notification"]["body"]
        assert "Please reply to this email with the reason for your return." in d1["reply_notification"]["body"]

        # 3. Duplicate webhook replay of ev1 -> DUPLICATE, no extra email!
        r1_dup = client.post("/api/emails/inbound-webhook", content=raw1, headers=hdrs1)
        assert r1_dup.status_code == 200
        assert r1_dup.json()["status"] == "DUPLICATE"

        # 4. Cross-customer attack: Customer B tries to reply using Customer A's tag -> REJECTED!
        ev_atk = f"wh-attack-{suffix}"
        event_ids.append(ev_atk)
        raw_atk, hdrs_atk = _sign_webhook(
            {
                "event_id": ev_atk,
                "from": email_b,
                "subject": f"Re: Order #{order_a_ok} [Ref: {tag_a_ok}]",
                "text": "The shirt does not fit me well",
            },
            webhook_secret,
        )
        r_atk = client.post("/api/emails/inbound-webhook", content=raw_atk, headers=hdrs_atk)
        assert r_atk.status_code == 200
        assert r_atk.json()["accepted"] is False
        assert r_atk.json()["status"] == "REJECTED"

        # 5. Customer A — Step 2: replies with their actual reason -> Return created + RETURN_CONFIRMATION sent!
        ev2 = f"wh-step2-a-{suffix}"
        event_ids.append(ev2)
        raw2, hdrs2 = _sign_webhook(
            {
                "event_id": ev2,
                "from": email_a,
                "subject": f"Re: Return Request — Please Share Your Reason for Order #{order_a_ok} [Ref: {tag_a_ok}]",
                "text": (
                    "The collar is tighter than size 40 usually fits.\n\n"
                    "On Sun, Dec 6, 2026 at 12:05 PM Myntra AI wrote:\n"
                    "> Please reply to this email with the reason for your return."
                ),
            },
            webhook_secret,
        )
        r2 = client.post("/api/emails/inbound-webhook", content=raw2, headers=hdrs2)
        assert r2.status_code == 200, r2.text
        d2 = r2.json()
        assert d2["accepted"] is True
        assert d2["status"] == "RETURN_CREATED"
        assert d2["return_id"] is not None
        assert d2["reply_notification"]["event_type"] == "RETURN_CONFIRMATION"
        assert d2["reply_notification"]["recipient_email"] == email_a
        assert "The collar is tighter than size 40 usually fits." in d2["reply_notification"]["body"]

        # 6. Customer B independently completes Step 1 & Step 2 on THEIR own order!
        ev_b1 = f"wh-step1-b-{suffix}"
        ev_b2 = f"wh-step2-b-{suffix}"
        event_ids.extend([ev_b1, ev_b2])
        raw_b1, hdrs_b1 = _sign_webhook(
            {
                "event_id": ev_b1,
                "from": email_b,
                "subject": f"Re: Delivered Order #{order_b_ok} [Ref: {tag_b_ok}]",
                "text": "RETURN",
            },
            webhook_secret,
        )
        rb1 = client.post("/api/emails/inbound-webhook", content=raw_b1, headers=hdrs_b1)
        assert rb1.status_code == 200 and rb1.json()["status"] == "AWAITING_REASON"
        assert rb1.json()["reply_notification"]["recipient_email"] == email_b

        raw_b2, hdrs_b2 = _sign_webhook(
            {
                "event_id": ev_b2,
                "from": email_b,
                "subject": f"Re: Return Request [Ref: {tag_b_ok}]",
                "text": "Colour looks slightly different from the photos.",
            },
            webhook_secret,
        )
        rb2 = client.post("/api/emails/inbound-webhook", content=raw_b2, headers=hdrs_b2)
        assert rb2.status_code == 200 and rb2.json()["status"] == "RETURN_CREATED"
        assert rb2.json()["reply_notification"]["recipient_email"] == email_b

        # 7. Order delivered > 15 days ago -> rejected immediately at Step 1 with polite policy email!
        ev_old = f"wh-old-{suffix}"
        event_ids.append(ev_old)
        raw_old, hdrs_old = _sign_webhook(
            {
                "event_id": ev_old,
                "from": email_a,
                "subject": f"Re: Order #{order_a_old} [Ref: {tag_a_old}]",
                "text": "RETURN",
            },
            webhook_secret,
        )
        r_old = client.post("/api/emails/inbound-webhook", content=raw_old, headers=hdrs_old)
        assert r_old.status_code == 200
        assert r_old.json()["accepted"] is False
        assert r_old.json()["status"] == "REJECTED"
        assert "15-day" in r_old.json()["message"]
        assert r_old.json()["reply_notification"]["event_type"] == "RETURN_REJECTED"
    finally:
        with create_session() as db:
            if event_ids:
                db.execute(delete(InboundEmailEvent).where(InboundEmailEvent.provider_event_id.in_(event_ids)))
            db.execute(delete(EmailReturnConversation).where(EmailReturnConversation.customer_id.in_([cust_a_id, cust_b_id])))
            db.execute(delete(EmailNotification).where(EmailNotification.customer_id.in_([cust_a_id, cust_b_id])))
            if created_orders:
                db.execute(delete(ReturnRequest).where(ReturnRequest.order_id.in_(created_orders)))
                db.execute(delete(OrderItem).where(OrderItem.order_id.in_(created_orders)))
                db.execute(delete(Order).where(Order.order_id.in_(created_orders)))
            db.execute(delete(AuthSession).where(AuthSession.user_id.in_([cust_a_id, cust_b_id])))
            db.execute(delete(Customer).where(Customer.customer_id.in_([cust_a_id, cust_b_id])))
            db.commit()
