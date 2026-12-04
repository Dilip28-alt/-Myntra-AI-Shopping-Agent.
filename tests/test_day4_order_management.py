"""
Day 4 Automated Tests — Full Order Management.

Covers:
1. Cart operations: update quantity (with live stock cap), live stock validation
   endpoint (`GET /api/cart/validate-stock`), and clear cart (`DELETE /api/cart`).
2. Checkout cancellation (`POST /api/orders/checkout/cancel`) preserving cart items
   while blocking order placement.
3. Order cancellation (`POST /api/orders/{order_id}/cancel`) atomically restoring
   PostgreSQL `product_variants.stock`, rejecting shipped orders, and blocking
   cross-customer cancellations.
4. Order tracking timeline (`GET /api/orders/{order_id}/track`) & 15-day return
   eligibility check (`GET /api/orders/{order_id}/return-eligibility`).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.app.database import create_session
from backend.app.main import app
from backend.app.models import (
    CartItem,
    Customer,
    Order,
    OrderItem,
    PendingCheckout,
    Product,
    ProductVariant,
    ReturnRequest,
)
from tests.auth_helpers import issue_bearer_headers_for_customer

client = TestClient(app)


def _create_temp_product(*, stock: int = 4, price: Decimal = Decimal("1199.00")) -> tuple[int, int]:
    with create_session() as db:
        product = Product(
            name="Day4 Test Black Formal Shirt",
            brand="Day4Brand",
            category="Shirts",
            price=price,
            colour="Black",
            description="Temporary Day 4 order management test product.",
        )
        db.add(product)
        db.flush()
        variant = ProductVariant(product_id=product.product_id, size="40", stock=stock)
        db.add(variant)
        db.commit()
        return product.product_id, variant.variant_id


def _cleanup_temp_product(product_id: int, customer_ids: list[int]) -> None:
    with create_session() as db:
        order_ids = list(
            db.scalars(select(OrderItem.order_id).where(OrderItem.product_id == product_id).distinct()).all()
        )
        if order_ids:
            db.execute(delete(ReturnRequest).where(ReturnRequest.order_id.in_(order_ids)))
            db.execute(delete(OrderItem).where(OrderItem.order_id.in_(order_ids)))
            db.execute(delete(Order).where(Order.order_id.in_(order_ids)))
        db.execute(delete(CartItem).where(CartItem.product_id == product_id))
        if customer_ids:
            db.execute(delete(PendingCheckout).where(PendingCheckout.customer_id.in_(customer_ids)))
        db.execute(delete(ProductVariant).where(ProductVariant.product_id == product_id))
        db.execute(delete(Product).where(Product.product_id == product_id))
        db.commit()


def test_cart_update_quantity_live_stock_validation_and_clear() -> None:
    """Test cart quantity updates, stock drop detection, and cart clearing."""
    product_id, variant_id = _create_temp_product(stock=4, price=Decimal("1000.00"))
    customer_id = 18
    headers = issue_bearer_headers_for_customer(customer_id)

    try:
        # 1. Add 1 unit to bag
        add_resp = client.post(
            "/api/cart/items",
            headers=headers,
            json={"product_id": product_id, "size": "40", "quantity": 1},
        )
        assert add_resp.status_code == 200, add_resp.text
        cart_item_id = add_resp.json()["items"][0]["cart_item_id"]

        # 2. Update quantity to 3 (within stock=4) -> succeeds
        upd_resp = client.patch(
            f"/api/cart/items/{cart_item_id}",
            headers=headers,
            json={"quantity": 3},
        )
        assert upd_resp.status_code == 200, upd_resp.text
        assert upd_resp.json()["total_quantity"] == 3
        assert Decimal(str(upd_resp.json()["total"])) == Decimal("3000.00")

        # 3. Updating quantity to 5 (> stock=4) -> 409 INSUFFICIENT_STOCK
        over_resp = client.patch(
            f"/api/cart/items/{cart_item_id}",
            headers=headers,
            json={"quantity": 5},
        )
        assert over_resp.status_code == 409
        assert over_resp.json()["error_code"] == "INSUFFICIENT_STOCK"

        # 4. Simulate another customer reducing warehouse stock to 2 while item sits in cart
        with create_session() as db:
            variant = db.get(ProductVariant, variant_id)
            assert variant is not None
            variant.stock = 2
            db.commit()

        val_resp = client.get("/api/cart/validate-stock", headers=headers)
        assert val_resp.status_code == 200
        val_data = val_resp.json()
        assert val_data["is_valid"] is False
        assert len(val_data["issues"]) == 1
        assert val_data["issues"][0]["available_stock"] == 2
        assert val_data["issues"][0]["requested_quantity"] == 3

        # 5. Clear cart -> empties bag cleanly
        clr_resp = client.delete("/api/cart", headers=headers)
        assert clr_resp.status_code == 200
        assert clr_resp.json()["item_count"] == 0
    finally:
        _cleanup_temp_product(product_id, [customer_id])


def test_checkout_cancel_and_order_cancel_restores_stock() -> None:
    """
    Test:
    1. Cancelling a pending checkout keeps cart items and blocks `place_order`.
    2. Confirming + placing an order deducts stock (4 -> 2).
    3. Cancelling that CONFIRMED order sets status=CANCELLED and restores stock (2 -> 4).
    4. Another customer cannot cancel this order (403).
    """
    product_id, variant_id = _create_temp_product(stock=4, price=Decimal("1200.00"))
    customer_id = 19
    headers = issue_bearer_headers_for_customer(customer_id)

    try:
        # Add 2 units
        add_resp = client.post(
            "/api/cart/items",
            headers=headers,
            json={"product_id": product_id, "size": "40", "quantity": 2},
        )
        assert add_resp.status_code == 200

        # Initiate then cancel checkout
        init_resp = client.post("/api/orders/checkout/initiate", headers=headers)
        assert init_resp.status_code == 200
        cancel_ck = client.post("/api/orders/checkout/cancel", headers=headers)
        assert cancel_ck.status_code == 200
        assert cancel_ck.json()["cancelled"] is True

        # Cart is still intact, and place_order fails
        assert client.get("/api/cart", headers=headers).json()["total_quantity"] == 2
        assert client.post("/api/orders/place", headers=headers).status_code == 409

        # Now initiate -> confirm -> place order
        init2 = client.post("/api/orders/checkout/initiate", headers=headers).json()
        conf = client.post(
            "/api/orders/checkout/confirm",
            headers=headers,
            json={"confirmation_token": init2["confirmation_token"]},
        )
        assert conf.status_code == 200
        placed = client.post("/api/orders/place", headers=headers)
        assert placed.status_code == 200
        order_id = placed.json()["order_id"]

        # Stock dropped 4 -> 2
        with create_session() as db:
            assert db.get(ProductVariant, variant_id).stock == 2

        # Another customer attempting to cancel -> 403 ACCESS_DENIED
        other_cancel = client.post(f"/api/orders/{order_id}/cancel", headers=issue_bearer_headers_for_customer(1))
        assert other_cancel.status_code == 403

        # Owner cancels CONFIRMED order -> succeeds and restores stock 2 -> 4
        owner_cancel = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
        assert owner_cancel.status_code == 200, owner_cancel.text
        assert owner_cancel.json()["status"] == "CANCELLED"

        with create_session() as db:
            assert db.get(ProductVariant, variant_id).stock == 4

        # Cancelling an already cancelled order -> 400 VALIDATION_ERROR
        double_cancel = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
        assert double_cancel.status_code == 400
    finally:
        _cleanup_temp_product(product_id, [customer_id])


def test_order_tracking_timeline_and_return_eligibility_endpoints() -> None:
    """Verify live tracking stepper, cancellation flags, and 15-day return eligibility."""
    now = datetime.now(timezone.utc)
    created_ids: list[int] = []

    with create_session() as db:
        customer = db.get(Customer, 1)
        product = db.scalar(select(Product).limit(1))
        assert customer is not None and product is not None

        def make_order(cust_id: int, status: str, delivered_days_ago: int | None) -> int:
            delivered_at = now - timedelta(days=delivered_days_ago) if delivered_days_ago is not None else None
            created_at = (delivered_at - timedelta(days=3)) if delivered_at else (now - timedelta(days=1))
            o = Order(
                customer_id=cust_id,
                status=status,
                total=product.price,
                delivery_address=customer.delivery_address,
                created_at=created_at,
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
            created_ids.append(o.order_id)
            return o.order_id

        recent_delivered_id = make_order(1, "DELIVERED", 4)
        old_delivered_id = make_order(1, "DELIVERED", 22)
        shipped_id = make_order(1, "SHIPPED", None)
        other_cust_id = make_order(2, "DELIVERED", 2)

    headers = issue_bearer_headers_for_customer(1)
    try:
        # 1. Recent delivered order (4 days ago) -> eligible (11 days remaining), cannot cancel
        t_recent = client.get(f"/api/orders/{recent_delivered_id}/track", headers=headers)
        assert t_recent.status_code == 200
        d_recent = t_recent.json()
        assert d_recent["can_cancel"] is False
        assert len(d_recent["timeline"]) == 4
        assert all(step["completed"] for step in d_recent["timeline"])
        assert d_recent["return_eligibility"]["eligible"] is True
        assert d_recent["return_eligibility"]["days_remaining"] == 11

        # 2. Old delivered order (22 days ago) -> ineligible
        elig_old = client.get(f"/api/orders/{old_delivered_id}/return-eligibility", headers=headers)
        assert elig_old.status_code == 200
        assert elig_old.json()["eligible"] is False
        assert elig_old.json()["days_remaining"] == 0

        # 3. Shipped order -> ineligible for return, cannot cancel, has estimated delivery
        t_ship = client.get(f"/api/orders/{shipped_id}/track", headers=headers)
        assert t_ship.status_code == 200
        d_ship = t_ship.json()
        assert d_ship["can_cancel"] is False
        assert d_ship["estimated_delivery"] is not None
        assert d_ship["return_eligibility"]["eligible"] is False
        assert client.post(f"/api/orders/{shipped_id}/cancel", headers=headers).status_code == 400

        # 4. Another customer's order -> 403 ACCESS_DENIED
        assert client.get(f"/api/orders/{other_cust_id}/track", headers=headers).status_code == 403
        assert client.get(f"/api/orders/{other_cust_id}/return-eligibility", headers=headers).status_code == 403
    finally:
        with create_session() as db:
            db.execute(delete(ReturnRequest).where(ReturnRequest.order_id.in_(created_ids)))
            db.execute(delete(OrderItem).where(OrderItem.order_id.in_(created_ids)))
            db.execute(delete(Order).where(Order.order_id.in_(created_ids)))
            db.commit()
