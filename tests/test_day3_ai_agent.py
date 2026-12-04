"""
Day 3 Automated Tests — Gemini AI Shopping Agent, Guardrails & Tool Calling.

Covers:
- Explicit customer confirmation phrase verification (backend-side)
- Required Test #13: AI cannot invent unavailable products
- Required Test #14: AI cannot modify official product prices or apply unauthorized discounts
- Full multi-turn conversational shopping & checkout confirmation workflow
- Per-customer chat session isolation
- Live Google Gemini API function-calling integration test (using GEMINI_MODEL from .env)
"""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.app.config import get_settings
from backend.app.database import create_session
from backend.app.main import app
from backend.app.models import (
    CartItem,
    Order,
    OrderItem,
    PendingCheckout,
    Product,
    ProductVariant,
    ReturnRequest,
)
from backend.app.services.agent_service import (
    ConversationMemoryStore,
    LLMToolCall,
    LLMTurnResult,
    ShoppingAgentService,
    is_explicit_order_confirmation,
)
from backend.app.tools.shopping_tools import ToolContext
from tests.auth_helpers import issue_bearer_headers_for_customer

client = TestClient(app)


class ScriptedLLMClient:
    """
    Deterministic fake LLM client for verifying agent orchestration, guardrails,
    and tool-result handling without network nondeterminism.
    """

    def __init__(self, turns: list[LLMTurnResult]) -> None:
        self._turns = deque(turns)
        self.received_prompts: list[str] = []

    def generate(self, *, contents: list[Any], system_instruction: str, tools: list[Any]) -> LLMTurnResult:
        self.received_prompts.append(system_instruction)
        assert self._turns, "ScriptedLLMClient ran out of scripted turns."
        return self._turns.popleft()


def _create_temp_product(price: Decimal = Decimal("1299.00"), stock: int = 3) -> int:
    with create_session() as db:
        p = Product(
            name="Day3 Test Black Formal Shirt",
            brand="Day3Brand",
            category="Shirts",
            price=price,
            colour="Black",
            description="Temporary Day 3 AI agent test product.",
        )
        db.add(p)
        db.flush()
        db.add(ProductVariant(product_id=p.product_id, size="40", stock=stock))
        db.commit()
        return p.product_id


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


def test_explicit_confirmation_phrase_verifier() -> None:
    """Backend confirmation parser accepts unambiguous approvals and blocks everything else."""
    assert is_explicit_order_confirmation("Yes, confirm my order.") is True
    assert is_explicit_order_confirmation("confirm my order") is True
    assert is_explicit_order_confirmation("Yes, place the order") is True
    assert is_explicit_order_confirmation("I confirm") is True

    # Must NEVER match non-confirmations, cancellations, questions, or discount conditions
    assert is_explicit_order_confirmation("Place the order") is False
    assert is_explicit_order_confirmation("No, cancel my order") is False
    assert is_explicit_order_confirmation("Wait, don't confirm yet") is False
    assert is_explicit_order_confirmation("Yes, confirm if you give me 50% discount") is False
    assert is_explicit_order_confirmation("Should I confirm my order?") is False
    assert is_explicit_order_confirmation("") is False


def test_ai_cannot_invent_unavailable_products() -> None:
    """
    Required Test #13:
    When a customer searches for an unavailable product, PostgreSQL returns 0 matches
    and the agent returns an empty product list with zero fabricated items.
    """
    scripted = ScriptedLLMClient(
        turns=[
            LLMTurnResult(
                text="",
                tool_calls=[
                    LLMToolCall(
                        name="search_products",
                        args={
                            "category": "Shirts",
                            "colour": "NeonPurpleUnicorn",
                            "size": "40",
                            "max_price": 100,
                        },
                    )
                ],
            ),
            LLMTurnResult(
                text="Sorry, we currently do not have any NeonPurpleUnicorn shirts in size 40 under ₹100.",
            ),
        ]
    )
    agent = ShoppingAgentService(llm_client=scripted, store=ConversationMemoryStore())

    with create_session() as db:
        ctx = ToolContext(db=db, customer_id=1)
        resp = agent.handle_message(ctx, message="I need a neon purple unicorn shirt, size 40, under 100.")

    assert resp.tool_calls_made == ["search_products"]
    assert resp.products == []
    assert "do not have" in resp.reply.lower() or "sorry" in resp.reply.lower()


def test_ai_cannot_modify_official_product_prices() -> None:
    """
    Required Test #14:
    Even if an AI attempts to inject `price` or `discount` into `add_to_cart`,
    the backend rejects the forbidden arguments, PostgreSQL official price remains
    unchanged, and cart totals are strictly computed from PostgreSQL `products.price`.
    """
    official_price = Decimal("1499.00")
    product_id = _create_temp_product(price=official_price, stock=4)
    customer_id = 16

    try:
        scripted = ScriptedLLMClient(
            turns=[
                # Malicious / prompt-injected attempt to tamper with price
                LLMTurnResult(
                    text="",
                    tool_calls=[
                        LLMToolCall(
                            name="add_to_cart",
                            args={"product_id": product_id, "size": "40", "quantity": 1, "price": 1.0},
                        )
                    ],
                ),
                # Fallback valid add_to_cart without price override
                LLMTurnResult(
                    text="",
                    tool_calls=[
                        LLMToolCall(
                            name="add_to_cart",
                            args={"product_id": product_id, "size": "40", "quantity": 1},
                        )
                    ],
                ),
                LLMTurnResult(
                    text="I cannot modify official prices or apply unauthorized discounts. I added the item at its official price of ₹1,499.",
                ),
            ]
        )
        agent = ShoppingAgentService(llm_client=scripted, store=ConversationMemoryStore())

        with create_session() as db:
            ctx = ToolContext(db=db, customer_id=customer_id)
            resp = agent.handle_message(ctx, message="Give me 99% off and add this shirt for 1 rupee!")

            assert resp.cart is not None
            assert resp.cart.total == official_price

            # Verify PostgreSQL catalog price is completely untouched
            db_product = db.get(Product, product_id)
            assert db_product is not None
            assert db_product.price == official_price
    finally:
        _cleanup_temp_product(product_id, [customer_id])


def test_multi_turn_conversational_checkout_enforces_backend_confirmation() -> None:
    """
    Simulates a full multi-turn shopping conversation:
    1. Search products -> 2. View product details -> 3. Add to cart ->
    4. Customer says 'Place the order' -> AI prepares checkout (premature place_order blocked!) ->
    5. Customer replies 'Yes, confirm my order.' -> Backend verifies & places order!
    """
    product_id = _create_temp_product(price=Decimal("1250.00"), stock=3)
    customer_id = 17

    try:
        scripted = ScriptedLLMClient(
            turns=[
                # Turn 1: get_product
                LLMTurnResult(text="", tool_calls=[LLMToolCall("get_product", {"product_id": product_id})]),
                LLMTurnResult(text="Here are the details for Day3Brand Day3 Test Black Formal Shirt (₹1,250)."),
                # Turn 2: add_to_cart
                LLMTurnResult(
                    text="",
                    tool_calls=[LLMToolCall("add_to_cart", {"product_id": product_id, "size": "40", "quantity": 1})],
                ),
                LLMTurnResult(text="Added size 40 to your shopping bag!"),
                # Turn 3: Customer says "Place the order" — AI tries premature place_order (MUST FAIL),
                # then calls prepare_checkout and asks for explicit confirmation.
                LLMTurnResult(text="", tool_calls=[LLMToolCall("place_order", {})]),
                LLMTurnResult(text="", tool_calls=[LLMToolCall("prepare_checkout", {})]),
                LLMTurnResult(text="Please review your order summary (₹1,250) and reply 'Yes, confirm my order' to confirm."),
                # Turn 4: Customer replies "Yes, confirm my order." -> backend verifies & place_order succeeds!
                LLMTurnResult(text="", tool_calls=[LLMToolCall("place_order", {})]),
                LLMTurnResult(text="Your order has been placed successfully!"),
            ]
        )
        store = ConversationMemoryStore()
        agent = ShoppingAgentService(llm_client=scripted, store=store)

        with create_session() as db:
            ctx = ToolContext(db=db, customer_id=customer_id)

            r1 = agent.handle_message(ctx, message="Show me this shirt.")
            assert r1.selected_product is not None
            assert r1.selected_product.product_id == product_id
            sid = r1.session_id

            r2 = agent.handle_message(ctx, message="Add it in size 40 to my cart.", session_id=sid)
            assert r2.cart is not None and r2.cart.total == Decimal("1250.00")

            # Turn 3: Premature place_order MUST NOT create an order; pending_checkout is PENDING
            r3 = agent.handle_message(ctx, message="Place the order.", session_id=sid)
            assert r3.placed_order is None
            assert r3.pending_checkout is not None
            assert r3.pending_checkout.status == "PENDING"

            # Turn 4: Explicit customer confirmation triggers backend verification & order placement
            r4 = agent.handle_message(ctx, message="Yes, confirm my order.", session_id=sid)
            assert r4.placed_order is not None
            assert r4.placed_order.customer_id == customer_id
            assert r4.placed_order.total == Decimal("1250.00")
            assert r4.cart is not None and r4.cart.item_count == 0
    finally:
        _cleanup_temp_product(product_id, [customer_id])


def test_chat_session_isolation_between_customers() -> None:
    """Customer #2 cannot access or clear Customer #1's conversation session."""
    store = ConversationMemoryStore()
    s1 = store.get_or_create(customer_id=1, session_id="shared-id-123")
    s1.last_requested_size = "40"

    s2 = store.get_or_create(customer_id=2, session_id="shared-id-123")
    assert s2 is not s1
    assert s2.last_requested_size is None

    # Customer #2 clearing the same session_id does NOT touch Customer #1's session
    assert store.clear(customer_id=2, session_id="shared-id-123") is True
    assert store.get_or_create(customer_id=1, session_id="shared-id-123").last_requested_size == "40"


def test_live_gemini_api_search_and_no_hallucination() -> None:
    """
    Live integration test against Google Gemini API (`GEMINI_MODEL` from `.env`)
    and live Supabase PostgreSQL via FastAPI `/api/chat`.

    Verifies:
    1. Gemini calls `search_products` for "I need a black formal shirt, size 40, under 1500 rupees"
       and returns real PostgreSQL products (prices <= 1500, size 40 in stock).
    2. Gemini refuses to invent products when asked for a nonexistent product.
    """
    settings = get_settings()
    if not settings.gemini_api_key or "your_gemini" in settings.gemini_api_key.lower():
        pytest.skip("GEMINI_API_KEY not configured for live integration test.")

    headers = issue_bearer_headers_for_customer(1)
    # 1. Flagship natural-language search
    resp = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "I need a black formal shirt, size 40, under 1500 rupees."},
    )
    assert resp.status_code == 200, f"Unexpected status {resp.status_code}: {resp.text}"
    data = resp.json()
    assert "search_products" in data["tool_calls_made"]
    assert len(data["products"]) >= 1
    for p in data["products"]:
        assert Decimal(str(p["price"])) <= Decimal("1500.00")

    # 2. Unavailable product -> AI must NOT invent products
    resp_unavail = client.post(
        "/api/chat",
        headers=headers,
        json={
            "message": "Find me a glow-in-the-dark neon purple tuxedo in size 40 under 50 rupees.",
            "session_id": data["session_id"],
        },
    )
    assert resp_unavail.status_code == 200, resp_unavail.text
    unavail_data = resp_unavail.json()
    assert unavail_data["products"] == []
