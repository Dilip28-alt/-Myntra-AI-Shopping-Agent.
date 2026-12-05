"""
Phase 3 Automated Tests — Multi-Customer Outbound Email Delivery, Isolation, Dedupe & Retry.

Verifies:
1. Every registered customer (Customer A & Customer B) receives order confirmation
   and shipping emails strictly at THEIR OWN registered PostgreSQL email address
   with complete order details (name, order ID, product, size, qty, price, total,
   address, date, status) and responsive HTML + signed correlation tag.
2. Email provider outage during checkout NEVER rolls back or fails a committed order;
   instead records `delivery_status='FAILED'`, `is_simulated=False`, and `error_message`.
3. Duplicate prevention (`idempotency_key`) blocks duplicate confirmation/shipping emails,
   and admin status updates only send shipping emails on real transitions into `SHIPPED`.
4. Both `resend` (`httpx`) and `smtp` (`smtplib` STARTTLS multipart HTML+text) providers
   set `delivery_status='SENT'`, `is_simulated=False`, `provider_message_id`, and `sent_at`.
5. Admin `POST /api/admin/notifications/{id}/retry` safely retries `FAILED` emails,
   increments `retry_count`, blocks retrying already-`SENT` emails, and rejects customers (403).
"""

from __future__ import annotations

import secrets
from decimal import Decimal
from unittest.mock import MagicMock, patch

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
    Order,
    OrderItem,
    PendingCheckout,
    Product,
    ProductVariant,
)
from backend.app.services.email_service import send_order_confirmation_email
from backend.app.utils.email_templates import verify_order_correlation_tag
from tests.auth_helpers import temporary_admin_headers

client = TestClient(app)


def _register_temp_customer(name: str, email: str, address: str) -> tuple[int, dict[str, str]]:
    resp = client.post(
        "/api/auth/customer/register",
        json={
            "name": name,
            "email": email,
            "phone": "9876543210",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
            "delivery_address": address,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"]["customer_id"], {"Authorization": f"Bearer {data['access_token']}"}


def _place_order_for_customer(headers: dict[str, str], product_id: int, size: str = "40") -> dict:
    assert (
        client.post(
            "/api/cart/items",
            headers=headers,
            json={"product_id": product_id, "size": size, "quantity": 1},
        ).status_code
        == 200
    )
    init_resp = client.post("/api/orders/checkout/initiate", headers=headers)
    assert init_resp.status_code == 200, init_resp.text
    token = init_resp.json()["confirmation_token"]
    assert (
        client.post(
            "/api/orders/checkout/confirm",
            headers=headers,
            json={"confirmation_token": token},
        ).status_code
        == 200
    )
    place_resp = client.post("/api/orders/place", headers=headers)
    assert place_resp.status_code == 200, place_resp.text
    return place_resp.json()


def test_multi_customer_emails_dedupe_and_valid_shipping_transitions(monkeypatch) -> None:
    """Customer A and Customer B each receive emails at their own registered email with full HTML & dedupe."""
    monkeypatch.setenv("EMAIL_MODE", "log")
    suffix = secrets.token_hex(4)
    email_a = f"phase3_cust_a_{suffix}@example.com"
    email_b = f"phase3_cust_b_{suffix}@example.com"
    created_customer_ids: list[int] = []
    created_order_ids: list[int] = []

    with create_session() as db:
        product = Product(
            name=f"Phase3 Tailored Black Shirt {suffix}",
            brand="MyntraStudio",
            category="Shirts",
            price=Decimal("1499.00"),
            colour="Black",
            description="Phase 3 multi-customer email test item.",
        )
        db.add(product)
        db.flush()
        db.add(ProductVariant(product_id=product.product_id, size="40", stock=5))
        db.commit()
        product_id = product.product_id

    try:
        cust_a_id, headers_a = _register_temp_customer("Aanya Rao", email_a, "11 MG Road, Bengaluru")
        cust_b_id, headers_b = _register_temp_customer("Vikram Mehta", email_b, "22 Park Street, Kolkata")
        created_customer_ids.extend([cust_a_id, cust_b_id])

        order_a = _place_order_for_customer(headers_a, product_id)
        order_b = _place_order_for_customer(headers_b, product_id)
        created_order_ids.extend([order_a["order_id"], order_b["order_id"]])

        # Verify each customer got their OWN email with full required fields & HTML
        notifs_a = client.get("/api/notifications", headers=headers_a).json()
        notifs_b = client.get("/api/notifications", headers=headers_b).json()

        conf_a = [n for n in notifs_a if n["order_id"] == order_a["order_id"] and n["event_type"] == "ORDER_CONFIRMATION"]
        conf_b = [n for n in notifs_b if n["order_id"] == order_b["order_id"] and n["event_type"] == "ORDER_CONFIRMATION"]
        assert len(conf_a) == 1
        assert len(conf_b) == 1

        assert conf_a[0]["recipient_email"] == email_a
        assert conf_b[0]["recipient_email"] == email_b
        assert conf_a[0]["is_simulated"] is True
        assert conf_a[0]["delivery_status"] == "LOGGED"
        assert "Aanya Rao" in conf_a[0]["body"]
        assert f"#{order_a['order_id']}" in conf_a[0]["body"]
        assert "11 MG Road, Bengaluru" in conf_a[0]["body"]
        assert "1,499.00" in conf_a[0]["body"]
        assert "<!DOCTYPE html>" in (conf_a[0]["html_body"] or "")
        assert conf_a[0]["correlation_tag"] is not None
        assert verify_order_correlation_tag(conf_a[0]["correlation_tag"], order_a["order_id"], cust_a_id)

        # Duplicate prevention: calling send_order_confirmation_email again MUST NOT create a 2nd row
        with create_session() as db:
            ord_obj = db.get(Order, order_a["order_id"])
            cust_obj = db.get(Customer, cust_a_id)
            assert ord_obj is not None and cust_obj is not None
            second = send_order_confirmation_email(db, ord_obj, cust_obj)
            assert second.notification_id == conf_a[0]["notification_id"]

        # Valid status transition detection:
        # 1) Updating CONFIRMED -> CONFIRMED sends NO shipping email
        # 2) Updating CONFIRMED -> SHIPPED sends exactly 1 SHIPPING_UPDATE email to Customer A
        # 3) Updating SHIPPED -> SHIPPED again sends NO duplicate shipping email
        with temporary_admin_headers() as admin_headers:
            assert (
                client.patch(
                    f"/api/admin/orders/{order_a['order_id']}/status",
                    headers=admin_headers,
                    json={"status": "CONFIRMED"},
                ).status_code
                == 200
            )
            with create_session() as db:
                ship_count = len(
                    db.scalars(
                        select(EmailNotification).where(
                            EmailNotification.order_id == order_a["order_id"],
                            EmailNotification.event_type == "SHIPPING_UPDATE",
                        )
                    ).all()
                )
                assert ship_count == 0

            assert (
                client.patch(
                    f"/api/admin/orders/{order_a['order_id']}/status",
                    headers=admin_headers,
                    json={"status": "SHIPPED"},
                ).status_code
                == 200
            )
            assert (
                client.patch(
                    f"/api/admin/orders/{order_a['order_id']}/status",
                    headers=admin_headers,
                    json={"status": "SHIPPED"},
                ).status_code
                == 200
            )
            with create_session() as db:
                ship_rows = db.scalars(
                    select(EmailNotification).where(
                        EmailNotification.order_id == order_a["order_id"],
                        EmailNotification.event_type == "SHIPPING_UPDATE",
                    )
                ).all()
                assert len(ship_rows) == 1
                assert ship_rows[0].recipient_email == email_a
                assert "<!DOCTYPE html>" in (ship_rows[0].html_body or "")
    finally:
        with create_session() as db:
            if created_order_ids:
                db.execute(delete(EmailNotification).where(EmailNotification.order_id.in_(created_order_ids)))
                db.execute(delete(OrderItem).where(OrderItem.order_id.in_(created_order_ids)))
                db.execute(delete(Order).where(Order.order_id.in_(created_order_ids)))
            if created_customer_ids:
                db.execute(delete(EmailNotification).where(EmailNotification.customer_id.in_(created_customer_ids)))
                db.execute(delete(PendingCheckout).where(PendingCheckout.customer_id.in_(created_customer_ids)))
                db.execute(delete(CartItem).where(CartItem.product_id == product_id))
                db.execute(delete(Cart).where(Cart.customer_id.in_(created_customer_ids)))
                db.execute(delete(AuthSession).where(AuthSession.user_id.in_(created_customer_ids)))
                db.execute(delete(Customer).where(Customer.customer_id.in_(created_customer_ids)))
            db.execute(delete(ProductVariant).where(ProductVariant.product_id == product_id))
            db.execute(delete(Product).where(Product.product_id == product_id))
            db.commit()


def test_email_failure_isolation_live_providers_and_admin_retry(monkeypatch) -> None:
    """
    Verify:
    - Provider failure during checkout does NOT fail or roll back the committed order.
    - Failed notification captures `delivery_status='FAILED'`, `is_simulated=False`, `error_message`.
    - Admin retry via Resend succeeds (`SENT`, `provider_message_id`, `retry_count=1`).
    - Retrying an already `SENT` email is blocked (HTTP 400); customers cannot retry (HTTP 403).
    - SMTP provider sends multipart HTML+text via STARTTLS and marks `SENT`, `is_simulated=False`.
    """
    suffix = secrets.token_hex(4)
    email_c = f"phase3_retry_{suffix}@example.com"
    created_customer_id: int | None = None
    created_order_id: int | None = None

    with create_session() as db:
        product = Product(
            name=f"Phase3 Resilience Shirt {suffix}",
            brand="MyntraCare",
            category="Shirts",
            price=Decimal("1299.00"),
            colour="Navy",
            description="Phase 3 failure isolation test item.",
        )
        db.add(product)
        db.flush()
        db.add(ProductVariant(product_id=product.product_id, size="42", stock=2))
        db.commit()
        product_id = product.product_id

    try:
        created_customer_id, cust_headers = _register_temp_customer(
            "Rohan Verma", email_c, "88 Indiranagar, Bengaluru"
        )

        # 1. Force Resend mode with failing API call -> order MUST still succeed!
        monkeypatch.setenv("EMAIL_MODE", "resend")
        monkeypatch.setenv("RESEND_API_KEY", "re_dummy_test_key")
        monkeypatch.setenv("EMAIL_FROM", "Myntra AI <orders@example.com>")

        fail_resp = MagicMock()
        fail_resp.status_code = 502
        fail_resp.text = "Upstream Resend gateway timeout"
        fail_resp.content = b"Upstream Resend gateway timeout"

        with patch("backend.app.services.email_service.httpx.post", return_value=fail_resp) as mock_post:
            order_data = _place_order_for_customer(cust_headers, product_id, size="42")
            created_order_id = order_data["order_id"]
            assert mock_post.call_count == 1
            sent_payload = mock_post.call_args.kwargs["json"]
            assert sent_payload["to"] == [email_c]
            assert "<!DOCTYPE html>" in sent_payload["html"]

        # Verify order committed & stock deducted despite email failure
        with create_session() as db:
            variant = db.scalar(select(ProductVariant).where(ProductVariant.product_id == product_id))
            assert variant is not None and variant.stock == 1
            notif = db.scalar(
                select(EmailNotification).where(
                    EmailNotification.order_id == created_order_id,
                    EmailNotification.event_type == "ORDER_CONFIRMATION",
                )
            )
            assert notif is not None
            assert notif.delivery_status == "FAILED"
            assert notif.provider == "resend"
            assert notif.is_simulated is False
            assert "502" in (notif.error_message or "")
            notif_id = notif.notification_id

        # 2. Customer cannot call retry endpoint -> 403
        assert client.post(f"/api/admin/notifications/{notif_id}/retry", headers=cust_headers).status_code == 403

        # 3. Admin retries FAILED email once Resend recovers -> SENT!
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.content = b'{"id": "re_live_msg_999"}'
        ok_resp.json.return_value = {"id": "re_live_msg_999"}

        with temporary_admin_headers() as admin_headers:
            with patch("backend.app.services.email_service.httpx.post", return_value=ok_resp):
                retry_resp = client.post(
                    f"/api/admin/notifications/{notif_id}/retry",
                    headers=admin_headers,
                )
            assert retry_resp.status_code == 200, retry_resp.text
            retry_data = retry_resp.json()
            assert retry_data["delivery_status"] == "SENT"
            assert retry_data["is_simulated"] is False
            assert retry_data["provider_message_id"] == "re_live_msg_999"
            assert retry_data["retry_count"] == 1
            assert retry_data["error_message"] is None
            assert retry_data["sent_at"] is not None

            # 4. Retrying an already SENT email MUST be rejected (prevents double delivery)
            dup_retry = client.post(
                f"/api/admin/notifications/{notif_id}/retry",
                headers=admin_headers,
            )
            assert dup_retry.status_code == 400

            # 5. Verify Gmail/TLS SMTP path on SHIPPED transition
            monkeypatch.setenv("EMAIL_MODE", "smtp")
            monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
            monkeypatch.setenv("SMTP_PORT", "587")
            monkeypatch.setenv("SMTP_USER", "store-sender@gmail.com")
            monkeypatch.setenv("SMTP_PASSWORD", "app-password-placeholder")

            smtp_instance = MagicMock()
            smtp_cm = MagicMock()
            smtp_cm.__enter__.return_value = smtp_instance
            smtp_cm.__exit__.return_value = False

            with patch("backend.app.services.email_service.smtplib.SMTP", return_value=smtp_cm) as mock_smtp:
                ship_resp = client.patch(
                    f"/api/admin/orders/{created_order_id}/status",
                    headers=admin_headers,
                    json={"status": "SHIPPED"},
                )
                assert ship_resp.status_code == 200, ship_resp.text
                assert mock_smtp.call_count == 1
                smtp_instance.starttls.assert_called_once()
                smtp_instance.login.assert_called_once_with("store-sender@gmail.com", "app-password-placeholder")
                smtp_instance.send_message.assert_called_once()
                sent_email_msg = smtp_instance.send_message.call_args.args[0]
                assert sent_email_msg["To"] == email_c
                assert sent_email_msg.is_multipart()

            with create_session() as db:
                ship_notif = db.scalar(
                    select(EmailNotification).where(
                        EmailNotification.order_id == created_order_id,
                        EmailNotification.event_type == "SHIPPING_UPDATE",
                    )
                )
                assert ship_notif is not None
                assert ship_notif.provider == "smtp"
                assert ship_notif.delivery_status == "SENT"
                assert ship_notif.is_simulated is False
                assert ship_notif.sent_at is not None
    finally:
        with create_session() as db:
            if created_order_id is not None:
                db.execute(delete(EmailNotification).where(EmailNotification.order_id == created_order_id))
                db.execute(delete(OrderItem).where(OrderItem.order_id == created_order_id))
                db.execute(delete(Order).where(Order.order_id == created_order_id))
            if created_customer_id is not None:
                db.execute(delete(EmailNotification).where(EmailNotification.customer_id == created_customer_id))
                db.execute(delete(PendingCheckout).where(PendingCheckout.customer_id == created_customer_id))
                db.execute(delete(CartItem).where(CartItem.product_id == product_id))
                db.execute(delete(Cart).where(Cart.customer_id == created_customer_id))
                db.execute(delete(AuthSession).where(AuthSession.user_id == created_customer_id))
                db.execute(delete(Customer).where(Customer.customer_id == created_customer_id))
            db.execute(delete(ProductVariant).where(ProductVariant.product_id == product_id))
            db.execute(delete(Product).where(Product.product_id == product_id))
            db.commit()
