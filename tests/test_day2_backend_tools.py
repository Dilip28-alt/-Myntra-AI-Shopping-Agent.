"""
Day 2 Automated Tests — FastAPI Backend, 8 Shopping Tools, Security & Concurrency.

Covers:
- FastAPI startup & PostgreSQL health check
- All 8 reusable shopping tools (`search_products`, `get_product`, `add_to_cart`,
  `view_cart`, `place_order`, `track_order`, `start_return`, `get_my_orders`)
- Explicit backend-verified order confirmation (rejects unconfirmed & fake AI flags)
- Non-negative stock & concurrent last-piece purchase race condition (2 threads)
- Strict customer ownership isolation (cannot view or return another customer's order)
- Return policy rules (<=15 days allowed, >15 days rejected, undelivered rejected, duplicate rejected)
- Rejection of forbidden tool arguments (`customer_id`, `price`, `confirmed`)
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.database import create_session
from backend.app.main import app
from backend.app.models import (
    Cart,
    CartItem,
    Customer,
    Order,
    OrderItem,
    PendingCheckout,
    Product,
    ProductVariant,
    ReturnRequest,
)
from backend.app.services.order_service import confirm_checkout_service, place_order_service
from backend.app.tools.shopping_tools import (
    ToolContext,
    add_to_cart,
    execute_tool,
    get_my_orders,
    get_product,
    place_order,
    prepare_checkout,
    search_products,
    start_return,
    track_order,
    view_cart,
)
from backend.app.utils.exceptions import (
    AccessDeniedError,
    InsufficientStockError,
    OrderConfirmationRequiredError,
    ReturnNotEligibleError,
)
from tests.auth_helpers import issue_bearer_headers_for_customer

client = TestClient(app)


def _create_temp_product(db: Session, *, stock: int = 5, price: Decimal = Decimal("1299.00")) -> tuple[int, int]:
    """Create a temporary isolated product + size 40 variant for write tests."""
    product = Product(
        name="Temp Test Black Formal Shirt",
        brand="TestBrand",
        category="Shirts",
        price=price,
        colour="Black",
        description="Temporary test product cleaned up after test execution.",
    )
    db.add(product)
    db.flush()
    variant = ProductVariant(product_id=product.product_id, size="40", stock=stock)
    db.add(variant)
    db.commit()
    return product.product_id, variant.variant_id


def _cleanup_temp_product_and_orders(product_id: int, customer_ids: list[int]) -> None:
    """Clean up temporary orders, returns, cart items, checkouts, and test product."""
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


def test_fastapi_health_and_authenticated_me_endpoint() -> None:
    """FastAPI starts cleanly, connects to PostgreSQL, and returns authenticated customer via JWT."""
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database_connected": True}

    # Unauthenticated /api/me must now return 401
    assert client.get("/api/me").status_code == 401

    me = client.get("/api/me", headers=issue_bearer_headers_for_customer(1))
    assert me.status_code == 200
    data = me.json()
    assert data["customer_id"] == 1
    assert data["email"] == "aarav.sharma@example.com"


def test_tool_search_products_returns_real_database_records(db_session: Session) -> None:
    """Tool 1: search_products returns real Black shirts in size 40 under ₹1500."""
    ctx = ToolContext(db=db_session, customer_id=1)
    result = search_products(ctx, category="Shirts", colour="Black", size="40", max_price=1500)

    assert result["total_matches"] >= 5
    for product in result["products"]:
        assert product["category"] == "Shirts"
        assert "black" in product["colour"].lower()
        assert Decimal(str(product["price"])) <= Decimal("1500.00")
        size_40 = [v for v in product["available_sizes"] if v["size"] == "40"]
        assert len(size_40) == 1
        assert size_40[0]["stock"] > 0


def test_tool_get_product_details(db_session: Session) -> None:
    """Tool 2: get_product returns complete product info and all size stock variants."""
    ctx = ToolContext(db=db_session, customer_id=1)
    first_product = db_session.scalar(select(Product).order_by(Product.product_id).limit(1))
    assert first_product is not None

    detail = get_product(ctx, product_id=first_product.product_id)
    assert detail["product_id"] == first_product.product_id
    assert detail["name"] == first_product.name
    assert Decimal(str(detail["price"])) == first_product.price
    assert len(detail["available_sizes"]) >= 1

    missing = execute_tool(ctx, "get_product", {"product_id": 999999})
    assert missing["ok"] is False
    assert missing["error_code"] == "NOT_FOUND"


def test_tool_add_to_cart_and_view_cart_uses_database_prices() -> None:
    """Tools 3 & 4: add_to_cart + view_cart calculate totals from official DB prices."""
    with create_session() as db:
        product_id, _ = _create_temp_product(db, stock=3, price=Decimal("1199.00"))
        # Pick a customer without a seeded cart (customer #10)
        customer_id = 10

    try:
        with create_session() as db:
            ctx = ToolContext(db=db, customer_id=customer_id)
            cart_after_add = add_to_cart(ctx, product_id=product_id, size="40", quantity=2)
            assert cart_after_add["customer_id"] == customer_id
            assert cart_after_add["total_quantity"] == 2
            assert Decimal(str(cart_after_add["total"])) == Decimal("2398.00")

            viewed = view_cart(ctx)
            assert viewed["total_quantity"] == 2
            assert Decimal(str(viewed["total"])) == Decimal("2398.00")

            # Attempting to exceed stock (2 + 2 = 4 > 3) must fail
            over_stock = execute_tool(
                ctx,
                "add_to_cart",
                {"product_id": product_id, "size": "40", "quantity": 2},
            )
            assert over_stock["ok"] is False
            assert over_stock["error_code"] == "INSUFFICIENT_STOCK"
    finally:
        _cleanup_temp_product_and_orders(product_id, [customer_id])


def test_order_placement_without_confirmation_must_fail() -> None:
    """
    Required Test #6:
    - Calling place_order directly fails.
    - Calling place_order after only prepare_checkout (without customer confirmation) fails.
    - Passing an AI-generated `confirmed=True` flag via execute_tool is explicitly rejected.
    """
    with create_session() as db:
        product_id, _ = _create_temp_product(db, stock=5, price=Decimal("1299.00"))
        customer_id = 11

    try:
        with create_session() as db:
            ctx = ToolContext(db=db, customer_id=customer_id)
            add_to_cart(ctx, product_id=product_id, size="40", quantity=1)

            # 1. Direct place_order without checkout initiation -> MUST FAIL
            with pytest.raises(OrderConfirmationRequiredError):
                place_order(ctx)

            # 2. Initiate pending checkout, still NOT confirmed by customer -> MUST FAIL
            summary = prepare_checkout(ctx)
            assert summary["status"] == "PENDING"
            with pytest.raises(OrderConfirmationRequiredError):
                place_order(ctx)

            # 3. AI attempting to inject `confirmed=True` -> REJECTED
            forged = execute_tool(ctx, "place_order", {"confirmed": True})
            assert forged["ok"] is False
            assert forged["error_code"] == "FORBIDDEN_ARGUMENT"

            # Stock must remain completely untouched (still 5)
            variant = db.scalar(
                select(ProductVariant).where(
                    ProductVariant.product_id == product_id, ProductVariant.size == "40"
                )
            )
            assert variant is not None and variant.stock == 5
    finally:
        _cleanup_temp_product_and_orders(product_id, [customer_id])


def test_order_placement_after_confirmation_succeeds() -> None:
    """
    Required Test #7 & #8:
    After explicit authenticated customer confirmation, place_order succeeds,
    decrements stock safely, records DB price, and clears the cart.
    """
    with create_session() as db:
        product_id, _ = _create_temp_product(db, stock=4, price=Decimal("1350.00"))
        customer_id = 12

    try:
        with create_session() as db:
            ctx = ToolContext(db=db, customer_id=customer_id)
            add_to_cart(ctx, product_id=product_id, size="40", quantity=2)

            summary = prepare_checkout(ctx)
            assert summary["status"] == "PENDING"

            # Explicit authenticated customer confirmation on backend
            confirmed = confirm_checkout_service(
                db,
                customer_id=customer_id,
                confirmation_token=summary["confirmation_token"],
            )
            assert confirmed.status == "CONFIRMED"
            assert confirmed.customer_confirmed_at is not None

            # Place order now succeeds
            order = place_order(ctx)
            assert order["customer_id"] == customer_id
            assert order["status"] == "CONFIRMED"
            assert Decimal(str(order["total"])) == Decimal("2700.00")
            assert len(order["items"]) == 1
            assert order["items"][0]["quantity"] == 2

            # Cart is cleared
            cart = view_cart(ctx)
            assert cart["item_count"] == 0

            # Stock reduced from 4 -> 2 (never negative)
            variant = db.scalar(
                select(ProductVariant).where(
                    ProductVariant.product_id == product_id, ProductVariant.size == "40"
                )
            )
            assert variant is not None and variant.stock == 2
    finally:
        _cleanup_temp_product_and_orders(product_id, [customer_id])


def test_two_customers_cannot_both_buy_last_piece_concurrently() -> None:
    """
    Required Test #8 & #9:
    Two customers add the last remaining unit (stock = 1), both confirm checkout,
    and both invoke `place_order_service` at the exact same moment via a Barrier.
    PostgreSQL `SELECT ... FOR UPDATE` must guarantee:
    - Exactly 1 customer succeeds.
    - Exactly 1 customer fails with `InsufficientStockError`.
    - Final stock in PostgreSQL is 0 (never negative).
    """
    with create_session() as db:
        product_id, _ = _create_temp_product(db, stock=1, price=Decimal("1499.00"))

    customer_a, customer_b = 13, 14

    try:
        # Prepare & confirm both customers' checkouts while stock == 1
        for cid in (customer_a, customer_b):
            with create_session() as db:
                ctx = ToolContext(db=db, customer_id=cid)
                add_to_cart(ctx, product_id=product_id, size="40", quantity=1)
                summary = prepare_checkout(ctx)
                confirm_checkout_service(
                    db,
                    customer_id=cid,
                    confirmation_token=summary["confirmation_token"],
                )

        barrier = threading.Barrier(2)

        def attempt_purchase(cid: int) -> tuple[int, str, str]:
            with create_session() as db:
                barrier.wait(timeout=10)
                try:
                    order = place_order_service(db, cid)
                    return (cid, "SUCCESS", str(order.order_id))
                except InsufficientStockError as exc:
                    return (cid, "INSUFFICIENT_STOCK", exc.message)

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(attempt_purchase, customer_a), pool.submit(attempt_purchase, customer_b)]
            outcomes = [f.result(timeout=30) for f in futures]

        statuses = [o[1] for o in outcomes]
        assert statuses.count("SUCCESS") == 1, f"Expected exactly 1 success, got: {outcomes}"
        assert statuses.count("INSUFFICIENT_STOCK") == 1, f"Expected exactly 1 stock rejection, got: {outcomes}"

        # Final stock MUST be 0 (never -1)
        with create_session() as db:
            variant = db.scalar(
                select(ProductVariant).where(
                    ProductVariant.product_id == product_id, ProductVariant.size == "40"
                )
            )
            assert variant is not None
            assert variant.stock == 0
    finally:
        _cleanup_temp_product_and_orders(product_id, [customer_a, customer_b])


def test_customer_ownership_and_forbidden_tool_arguments(db_session: Session) -> None:
    """
    Required Test #10 & Security Checks:
    - Customer #1 can view their own orders via `get_my_orders` and `track_order`.
    - Customer #1 CANNOT access another customer's order via `track_order` or API.
    - Passing `customer_id` or `price` in tool arguments is strictly rejected.
    """
    ctx1 = ToolContext(db=db_session, customer_id=1)

    my_orders = get_my_orders(ctx1)
    assert my_orders["customer_id"] == 1
    assert my_orders["total_orders"] >= 1
    assert all(o["customer_id"] == 1 for o in my_orders["orders"])

    # Own order works
    own_order_id = my_orders["orders"][0]["order_id"]
    tracked = track_order(ctx1, order_id=own_order_id)
    assert tracked["order_id"] == own_order_id

    # Another customer's order MUST fail
    other_order = db_session.scalar(select(Order).where(Order.customer_id != 1).limit(1))
    assert other_order is not None

    with pytest.raises(AccessDeniedError):
        track_order(ctx1, order_id=other_order.order_id)

    # Same check over HTTP endpoint -> HTTP 403
    resp = client.get(f"/api/orders/{other_order.order_id}", headers=issue_bearer_headers_for_customer(1))
    assert resp.status_code == 403
    assert resp.json()["error_code"] == "ACCESS_DENIED"

    # Reject AI attempting to override customer_id or price
    bad_cust = execute_tool(ctx1, "get_my_orders", {"customer_id": 2})
    assert bad_cust["ok"] is False
    assert bad_cust["error_code"] == "FORBIDDEN_ARGUMENT"

    bad_price = execute_tool(
        ctx1,
        "add_to_cart",
        {"product_id": 1, "size": "40", "quantity": 1, "price": 1.0},
    )
    assert bad_price["ok"] is False
    assert bad_price["error_code"] == "FORBIDDEN_ARGUMENT"


def test_return_policy_within_15_days_and_after_15_days() -> None:
    """
    Required Tests #11 & #12:
    - Delivered order within 15 days -> return allowed.
    - Duplicate return on same order -> rejected.
    - Delivered order older than 15 days -> rejected.
    - Shipped (not delivered) order -> rejected.
    - Another customer's delivered order -> rejected with AccessDeniedError.
    """
    now = datetime.now(timezone.utc)
    created_order_ids: list[int] = []

    with create_session() as db:
        customer = db.get(Customer, 1)
        product = db.scalar(select(Product).limit(1))
        assert customer is not None and product is not None

        def make_order(cust_id: int, status: str, delivered_days_ago: int | None) -> int:
            delivered_at = now - timedelta(days=delivered_days_ago) if delivered_days_ago is not None else None
            created_at = (delivered_at - timedelta(days=3)) if delivered_at else (now - timedelta(days=2))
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
            created_order_ids.append(o.order_id)
            return o.order_id

        recent_order_id = make_order(1, "DELIVERED", 5)     # Eligible (<= 15 days)
        old_order_id = make_order(1, "DELIVERED", 20)       # Ineligible (> 15 days)
        shipped_order_id = make_order(1, "SHIPPED", None)   # Ineligible (not delivered)
        other_cust_order_id = make_order(2, "DELIVERED", 3) # Owned by customer #2

    try:
        with create_session() as db:
            ctx = ToolContext(db=db, customer_id=1)

            # 1. Return within 15 days -> ALLOWED
            ret = start_return(ctx, order_id=recent_order_id, reason="Size is slightly tight on shoulders")
            assert ret["order_id"] == recent_order_id
            assert ret["status"] == "REQUESTED"

            # 2. Duplicate return on same order -> REJECTED
            with pytest.raises(ReturnNotEligibleError):
                start_return(ctx, order_id=recent_order_id, reason="Trying to submit duplicate return")

            # 3. Return after 15 days -> REJECTED
            with pytest.raises(ReturnNotEligibleError):
                start_return(ctx, order_id=old_order_id, reason="Changed my mind after 20 days")

            # 4. Return on undelivered order -> REJECTED
            with pytest.raises(ReturnNotEligibleError):
                start_return(ctx, order_id=shipped_order_id, reason="Order still in transit")

            # 5. Return on another customer's order -> ACCESS DENIED
            with pytest.raises(AccessDeniedError):
                start_return(ctx, order_id=other_cust_order_id, reason="Not my order")
    finally:
        with create_session() as db:
            db.execute(delete(ReturnRequest).where(ReturnRequest.order_id.in_(created_order_ids)))
            db.execute(delete(OrderItem).where(OrderItem.order_id.in_(created_order_ids)))
            db.execute(delete(Order).where(Order.order_id.in_(created_order_ids)))
            db.commit()


def test_fastapi_endpoints_search_and_checkout_rejection() -> None:
    """Verify REST API search endpoint and unconfirmed /api/orders/place rejection."""
    resp = client.get(
        "/api/products/search",
        params={"category": "Shirts", "colour": "Black", "size": "40", "max_price": 1500},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_matches"] >= 5

    # Placing an order directly via HTTP without confirmation must fail with 409
    place_resp = client.post("/api/orders/place", headers=issue_bearer_headers_for_customer(15))
    assert place_resp.status_code == 409
    assert place_resp.json()["error_code"] == "CONFIRMATION_REQUIRED"
