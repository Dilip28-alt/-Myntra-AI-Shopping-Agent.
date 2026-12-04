"""
Day 5 Automated Tests — MCP Server (JSON-RPC 2.0) & Email Automation.

Covers:
1. Automated Order Confirmation email logged on order placement.
2. Automated Shipping & Delivery update email generation.
3. Automated Inbound Email-Based Return Processing:
   - Delivered order <= 15 days -> accepted, ReturnRequest created, RETURN_CONFIRMATION email logged.
   - Delivered order > 15 days -> rejected, RETURN_REJECTED reply email logged.
   - Another customer's order -> rejected (ACCESS_DENIED), no private leak.
4. MCP Server (`mcp_server/server.py`):
   - `initialize` handshake
   - `tools/list` schema security check (zero `customer_id`/`price`/`confirmed` args exposed)
   - `tools/call` for `search_products` (returns live PostgreSQL products)
   - `tools/call` for `place_order` without confirmation (blocked with `isError=True`)
   - `resources/list` & `resources/read`
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.app.database import create_session
from backend.app.main import app
from backend.app.models import (
    CartItem,
    Customer,
    EmailNotification,
    Order,
    OrderItem,
    PendingCheckout,
    Product,
    ProductVariant,
    ReturnRequest,
)
from backend.app.services.email_service import send_shipping_update_email
from mcp_server.server import MyntraMCPServer
from tests.auth_helpers import issue_bearer_headers_for_customer

client = TestClient(app)


def test_automated_order_confirmation_and_shipping_emails() -> None:
    """Placing an order automatically logs an ORDER_CONFIRMATION email; shipping logs SHIPPING_UPDATE."""
    customer_id = 20
    headers = issue_bearer_headers_for_customer(customer_id)

    with create_session() as db:
        product = Product(
            name="Day5 Email Test Black Shirt",
            brand="Day5Brand",
            category="Shirts",
            price=Decimal("1399.00"),
            colour="Black",
            description="Temporary Day 5 email test product.",
        )
        db.add(product)
        db.flush()
        db.add(ProductVariant(product_id=product.product_id, size="40", stock=3))
        db.commit()
        product_id = product.product_id

    created_order_id = None
    try:
        assert client.post(
            "/api/cart/items",
            headers=headers,
            json={"product_id": product_id, "size": "40", "quantity": 1},
        ).status_code == 200

        init_data = client.post("/api/orders/checkout/initiate", headers=headers).json()
        assert client.post(
            "/api/orders/checkout/confirm",
            headers=headers,
            json={"confirmation_token": init_data["confirmation_token"]},
        ).status_code == 200

        placed = client.post("/api/orders/place", headers=headers)
        assert placed.status_code == 200
        created_order_id = placed.json()["order_id"]

        # Verify automated ORDER_CONFIRMATION notification exists via GET /api/notifications
        notifs = client.get("/api/notifications", headers=headers).json()
        order_conf = [
            n for n in notifs if n["order_id"] == created_order_id and n["event_type"] == "ORDER_CONFIRMATION"
        ]
        assert len(order_conf) == 1
        assert f"Order #{created_order_id}" in order_conf[0]["subject"]

        # Trigger shipping update email
        with create_session() as db:
            order = db.get(Order, created_order_id)
            customer = db.get(Customer, customer_id)
            assert order is not None and customer is not None
            order.status = "SHIPPED"
            db.commit()
            ship_notif = send_shipping_update_email(db, order=order, customer=customer)
            assert ship_notif.event_type == "SHIPPING_UPDATE"
            assert f"MYN{created_order_id:06d}" in ship_notif.body
    finally:
        with create_session() as db:
            if created_order_id is not None:
                db.execute(delete(EmailNotification).where(EmailNotification.order_id == created_order_id))
                db.execute(delete(OrderItem).where(OrderItem.order_id == created_order_id))
                db.execute(delete(Order).where(Order.order_id == created_order_id))
            db.execute(delete(CartItem).where(CartItem.product_id == product_id))
            db.execute(delete(PendingCheckout).where(PendingCheckout.customer_id == customer_id))
            db.execute(delete(ProductVariant).where(ProductVariant.product_id == product_id))
            db.execute(delete(Product).where(Product.product_id == product_id))
            db.commit()


def test_inbound_email_based_return_requests() -> None:
    """Inbound return email endpoint enforces ownership & 15-day policy and logs reply emails."""
    now = datetime.now(timezone.utc)
    created_orders: list[int] = []

    with create_session() as db:
        customer = db.get(Customer, 1)
        product = db.scalar(select(Product).limit(1))
        assert customer is not None and product is not None
        sender_email = customer.email

        def make_order(cust_id: int, days_ago: int) -> int:
            delivered_at = now - timedelta(days=days_ago)
            o = Order(
                customer_id=cust_id,
                status="DELIVERED",
                total=product.price,
                delivery_address=customer.delivery_address,
                created_at=delivered_at - timedelta(days=3),
                delivered_at=delivered_at,
            )
            db.add(o)
            db.flush()
            db.add(
                OrderItem(
                    order_id=o.order_id,
                    product_id=product.product_id,
                    size="40",
                    quantity=1,
                    price=product.price,
                )
            )
            db.commit()
            created_orders.append(o.order_id)
            return o.order_id

        eligible_order_id = make_order(1, 4)
        expired_order_id = make_order(1, 21)
        other_order_id = make_order(2, 3)

    try:
        # 1. Eligible email return (4 days ago) -> ACCEPTED + RETURN_CONFIRMATION email
        r_ok = client.post(
            "/api/emails/inbound-return",
            json={
                "sender_email": sender_email,
                "subject": f"Return request for Order #{eligible_order_id}",
                "body": "The shirt sleeves are slightly short, please arrange pickup.",
            },
        )
        assert r_ok.status_code == 200, r_ok.text
        d_ok = r_ok.json()
        assert d_ok["accepted"] is True
        assert d_ok["return_id"] is not None
        assert d_ok["reply_notification"]["event_type"] == "RETURN_CONFIRMATION"

        # 2. Expired email return (21 days ago) -> REJECTED + RETURN_REJECTED email
        r_old = client.post(
            "/api/emails/inbound-return",
            json={
                "sender_email": sender_email,
                "subject": f"Need return on Order #{expired_order_id}",
                "body": "I want to return this shirt after 3 weeks.",
            },
        )
        assert r_old.status_code == 200
        d_old = r_old.json()
        assert d_old["accepted"] is False
        assert "15-day" in d_old["message"]
        assert d_old["reply_notification"]["event_type"] == "RETURN_REJECTED"

        # 3. Another customer's order -> REJECTED (ACCESS_DENIED)
        r_other = client.post(
            "/api/emails/inbound-return",
            json={
                "sender_email": sender_email,
                "subject": f"Return Order #{other_order_id}",
                "body": "Trying to return someone else's order via email.",
            },
        )
        assert r_other.status_code == 200
        assert r_other.json()["accepted"] is False
        assert "permission" in r_other.json()["message"].lower()
    finally:
        with create_session() as db:
            db.execute(delete(EmailNotification).where(EmailNotification.order_id.in_(created_orders)))
            # Clean up any RETURN_REJECTED log for other_order_id (where order_id was safely omitted)
            db.execute(
                delete(EmailNotification).where(
                    EmailNotification.customer_id == 1,
                    EmailNotification.subject == f"Return Request Update — Order #{other_order_id}",
                )
            )
            db.execute(delete(ReturnRequest).where(ReturnRequest.order_id.in_(created_orders)))
            db.execute(delete(OrderItem).where(OrderItem.order_id.in_(created_orders)))
            db.execute(delete(Order).where(Order.order_id.in_(created_orders)))
            db.commit()


def test_mcp_server_jsonrpc_protocol_and_security() -> None:
    """Verify MCP JSON-RPC 2.0 handshake, tools/list security, tools/call, and resources."""
    server = MyntraMCPServer(customer_id=1)

    # 1. Initialize handshake
    init_resp = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "myntra-ai-shopping-agent-mcp"
    assert "tools" in init_resp["result"]["capabilities"]

    # 2. tools/list — verify ZERO sensitive params exposed
    list_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tools = list_resp["result"]["tools"]
    tool_names = {t["name"] for t in tools}
    assert {"search_products", "get_product", "add_to_cart", "view_cart", "place_order", "track_order", "start_return", "get_my_orders"}.issubset(tool_names)
    for t in tools:
        props = set(t["inputSchema"].get("properties", {}).keys())
        assert not (props & {"customer_id", "price", "discount", "confirmed"})

    # 3. tools/call -> search_products returns real PostgreSQL records
    search_resp = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "search_products",
                "arguments": {"category": "Shirts", "colour": "Black", "size": "40", "max_price": 1500},
            },
        }
    )
    assert search_resp["result"]["isError"] is False
    payload = json.loads(search_resp["result"]["content"][0]["text"])
    assert payload["ok"] is True
    assert payload["data"]["total_matches"] >= 5

    # 4. tools/call -> place_order without confirmation MUST FAIL
    place_resp = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "place_order", "arguments": {}},
        }
    )
    assert place_resp["result"]["isError"] is True
    err_payload = json.loads(place_resp["result"]["content"][0]["text"])
    assert err_payload["error_code"] == "CONFIRMATION_REQUIRED"

    # 5. resources/list & resources/read
    res_list = server.handle_request({"jsonrpc": "2.0", "id": 5, "method": "resources/list"})
    uris = {r["uri"] for r in res_list["result"]["resources"]}
    assert "myntra://policy/returns" in uris

    policy_read = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "resources/read",
            "params": {"uri": "myntra://policy/returns"},
        }
    )
    policy_json = json.loads(policy_read["result"]["contents"][0]["text"])
    assert policy_json["return_window_days"] == 15
