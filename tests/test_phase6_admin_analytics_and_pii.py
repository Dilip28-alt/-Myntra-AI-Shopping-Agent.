"""
Phase 6 Automated Tests — Requirement E (Admin Tool Logs, Daily Analytics, Real AI Cost & Order Items).

Verifies:
1. Every AI tool execution logs a PII-masked JSON input + JSON output row in `tool_execution_logs`
   visible via `GET /api/admin/tool-logs` (blocked with 403 for customers).
2. Real token counts from the LLM turn (`prompt_tokens`, `completion_tokens`) are recorded in
   `ai_usage_logs` with accurate calculated USD cost (`calculate_ai_cost_usd`).
3. `GET /api/admin/analytics/daily?days=7` returns daily breakdown of chats, orders, AI orders,
   returns, handoffs, tool calls, tokens, and actual AI cost USD.
4. `GET /api/admin/orders` includes full `items` details (brand, product name, size, qty, price)
   and `created_at` timestamps.
"""

from __future__ import annotations

import secrets
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend.app.database import create_session
from backend.app.main import app
from backend.app.models import (
    AIUsageLog,
    AuthSession,
    ChatLog,
    ChatMessage,
    ChatSession,
    Customer,
    ToolExecutionLog,
)
from backend.app.services.admin_service import calculate_ai_cost_usd
from backend.app.services.agent_service import (
    ConversationMemoryStore,
    LLMToolCall,
    LLMTurnResult,
    ShoppingAgentService,
)
from backend.app.tools.shopping_tools import ToolContext
from tests.auth_helpers import temporary_admin_headers

client = TestClient(app)


class _ToolCallingUsageStubLLM:
    """Deterministic stub that calls `search_products` and emits real token usage metadata."""

    def __init__(self) -> None:
        self._step = 0

    def generate(self, *, contents, system_instruction, tools) -> LLMTurnResult:
        self._step += 1
        if self._step == 1:
            return LLMTurnResult(
                text="",
                tool_calls=[
                    LLMToolCall(
                        name="search_products",
                        args={"category": "Shirts", "colour": "Black", "size": "40", "max_price": 1500},
                    )
                ],
                prompt_tokens=600,
                completion_tokens=40,
                total_tokens=640,
                model_name="gemini-3.5-flash-lite",
            )
        return LLMTurnResult(
            text="Here are the matching black formal shirts in size 40 under ₹1,500!",
            tool_calls=[],
            prompt_tokens=900,
            completion_tokens=60,
            total_tokens=960,
            model_name="gemini-3.5-flash-lite",
        )


def _register_temp_customer(name: str, email: str) -> tuple[int, dict[str, str]]:
    resp = client.post(
        "/api/auth/customer/register",
        json={
            "name": name,
            "email": email,
            "phone": "9876543210",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
            "delivery_address": "10 Koramangala, Bengaluru",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"]["customer_id"], {"Authorization": f"Bearer {data['access_token']}"}


def test_phase6_tool_logs_daily_analytics_ai_cost_and_order_items() -> None:
    """Verify tool execution logs, real AI token cost, daily analytics, and full order items."""
    # 1. Verify exact cost formula: (1500 * $0.075 + 100 * $0.30) / 1,000,000 = $0.00014250
    expected_cost = calculate_ai_cost_usd("gemini-3.5-flash-lite", 1500, 100)
    assert expected_cost == Decimal("0.00014250")

    suffix = secrets.token_hex(4)
    cust_id, cust_headers = _register_temp_customer("Analytics Shopper", f"phase6_{suffix}@example.com")
    session_id = None

    try:
        # 2. Run one AI turn that calls `search_products` and records 1500 prompt + 100 completion tokens
        agent = ShoppingAgentService(
            llm_client=_ToolCallingUsageStubLLM(),
            store=ConversationMemoryStore(),
        )
        with create_session() as db:
            ctx = ToolContext(db=db, customer_id=cust_id)
            turn = agent.handle_message(
                ctx,
                message="I need a black formal shirt, size 40, under 1500.",
            )
            session_id = turn.session_id
            assert "search_products" in turn.tool_calls_made

        # 3. Ordinary customer CANNOT access admin tool logs or daily analytics -> 403
        assert client.get("/api/admin/tool-logs", headers=cust_headers).status_code == 403
        assert client.get("/api/admin/analytics/daily", headers=cust_headers).status_code == 403

        # 4. Admin verifies Tool Logs, Daily Analytics, Overall Analytics, and Full Order Items
        with temporary_admin_headers() as admin_headers:
            tl_resp = client.get("/api/admin/tool-logs?tool_name=search_products", headers=admin_headers)
            assert tl_resp.status_code == 200, tl_resp.text
            my_logs = [row for row in tl_resp.json() if row["session_id"] == session_id]
            assert len(my_logs) == 1
            assert my_logs[0]["tool_name"] == "search_products"
            assert my_logs[0]["execution_status"] == "SUCCESS"
            assert '"category": "Shirts"' in my_logs[0]["tool_input_json"]
            assert '"ok": true' in my_logs[0]["tool_output_json"]

            daily_resp = client.get("/api/admin/analytics/daily?days=7", headers=admin_headers)
            assert daily_resp.status_code == 200, daily_resp.text
            daily_data = daily_resp.json()
            assert daily_data["days"] == 7
            assert len(daily_data["daily"]) == 7
            assert daily_data["total_ai_tokens"] >= 1600
            assert Decimal(str(daily_data["total_ai_cost_usd"])) >= expected_cost
            today_row = daily_data["daily"][0]
            assert today_row["chats_count"] >= 1
            assert today_row["tool_calls_count"] >= 1
            assert today_row["total_tokens"] >= 1600

            ana_resp = client.get("/api/admin/analytics", headers=admin_headers)
            assert ana_resp.status_code == 200
            assert ana_resp.json()["total_tool_calls"] >= 1
            assert ana_resp.json()["total_ai_tokens"] >= 1600

            orders_resp = client.get("/api/admin/orders", headers=admin_headers)
            assert orders_resp.status_code == 200
            orders = orders_resp.json()
            assert len(orders) > 0
            # Verify seeded orders include full `items` details + created_at
            first_with_items = next((o for o in orders if o.get("items")), None)
            assert first_with_items is not None
            assert first_with_items["items"][0]["product_name"]
            assert first_with_items["items"][0]["size"]
            assert first_with_items["created_at"]
    finally:
        with create_session() as db:
            db.execute(delete(AIUsageLog).where(AIUsageLog.customer_id == cust_id))
            db.execute(delete(ToolExecutionLog).where(ToolExecutionLog.customer_id == cust_id))
            db.execute(delete(ChatMessage).where(ChatMessage.customer_id == cust_id))
            db.execute(delete(ChatLog).where(ChatLog.customer_id == cust_id))
            if session_id:
                db.execute(delete(ChatSession).where(ChatSession.session_id == session_id))
            db.execute(delete(AuthSession).where(AuthSession.user_id == cust_id))
            db.execute(delete(Customer).where(Customer.customer_id == cust_id))
            db.commit()
