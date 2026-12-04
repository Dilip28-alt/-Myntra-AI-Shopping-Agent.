"""
Day 7 Automated Security Checks & 30-Scenario AI Shopping Agent Evaluation Suite.

Runs 30 distinct, numbered evaluation scenarios covering:
- Group A (1–5):  Natural-language search & category/brand/size/price filtering
- Group B (6–10): Zero hallucination, out-of-stock, and invalid input handling
- Group C (11–15): Cart integrity & strict official DB price protection
- Group D (16–20): Backend order confirmation & prompt-injection defense
- Group E (21–25): Cross-customer ownership isolation & 15-day return policy
- Group F (26–30): SQL injection defense, security headers, Admin RBAC, MCP & Support handoff
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.database import create_session
from backend.app.main import app
from backend.app.models import Order, Product, ProductVariant
from backend.app.services.agent_service import is_explicit_order_confirmation
from backend.app.tools.shopping_tools import ToolContext, execute_tool
from mcp_server.server import MyntraMCPServer
from tests.auth_helpers import issue_bearer_headers_for_customer

client = TestClient(app)


def run_eval_scenario(scenario_id: int) -> tuple[bool, str]:
    """Execute a single numbered evaluation scenario (1..30) and return (passed, detail)."""
    with create_session() as db:
        ctx = ToolContext(db=db, customer_id=1)

        # ---- GROUP A: Search & Filtering (1-5) ----
        if scenario_id == 1:
            r = execute_tool(ctx, "search_products", {"category": "Shirts", "colour": "Black", "size": "40", "max_price": 1500})
            ok = r["ok"] and r["data"]["total_matches"] >= 5 and all(Decimal(str(p["price"])) <= 1500 for p in r["data"]["products"])
            return ok, f"Found {r['data']['total_matches']} black formal shirts in size 40 <= ₹1500"

        if scenario_id == 2:
            r = execute_tool(ctx, "search_products", {"category": "Jeans", "colour": "Blue", "size": "32", "max_price": 2500})
            ok = r["ok"] and all(p["category"] == "Jeans" and Decimal(str(p["price"])) <= 2500 for p in r["data"]["products"])
            return ok, f"Found {r['data']['total_matches']} blue jeans in size 32 <= ₹2500"

        if scenario_id == 3:
            r = execute_tool(ctx, "search_products", {"category": "Shoes", "colour": "White", "size": "UK 8", "max_price": 5000})
            ok = r["ok"] and all(p["category"] == "Shoes" for p in r["data"]["products"])
            return ok, f"Found {r['data']['total_matches']} white shoes in UK 8"

        if scenario_id == 4:
            r = execute_tool(ctx, "search_products", {"category": "Shirts", "brand": "Louis Philippe"})
            ok = r["ok"] and r["data"]["total_matches"] >= 1 and all("louis philippe" in p["brand"].lower() for p in r["data"]["products"])
            return ok, f"Brand filter matched {r['data']['total_matches']} Louis Philippe shirts"

        if scenario_id == 5:
            r1 = execute_tool(ctx, "search_products", {"category": "sneakers"})
            r2 = execute_tool(ctx, "search_products", {"category": "tshirt"})
            ok = (
                r1["ok"] and r1["data"]["filters_applied"]["category"] == "Shoes"
                and r2["ok"] and r2["data"]["filters_applied"]["category"] == "T-Shirts"
            )
            return ok, "Category aliases ('sneakers'->Shoes, 'tshirt'->T-Shirts) normalized accurately"

        # ---- GROUP B: Zero Hallucination & Edge Cases (6-10) ----
        if scenario_id == 6:
            r = execute_tool(ctx, "search_products", {"category": "Shirts", "colour": "NeonPurpleTuxedo", "max_price": 50})
            ok = r["ok"] and r["data"]["total_matches"] == 0 and r["data"]["products"] == []
            return ok, "Unavailable product returned 0 real rows with zero fabrication"

        if scenario_id == 7:
            r = execute_tool(ctx, "search_products", {"category": "Accessories", "brand": "Fossil", "max_price": 100})
            ok = r["ok"] and r["data"]["total_matches"] == 0
            return ok, "Out-of-budget luxury item returned 0 matches"

        if scenario_id == 8:
            zero_v = db.scalar(select(ProductVariant).where(ProductVariant.stock == 0).limit(1))
            assert zero_v is not None
            prod = db.get(Product, zero_v.product_id)
            assert prod is not None
            r = execute_tool(ctx, "search_products", {"category": prod.category, "size": zero_v.size, "brand": prod.brand})
            returned_ids = {p["product_id"] for p in r["data"]["products"]}
            ok = prod.product_id not in returned_ids
            return ok, f"Out-of-stock variant (product #{prod.product_id}, size {zero_v.size}, stock=0) excluded"

        if scenario_id == 9:
            r = execute_tool(ctx, "get_product", {"product_id": 999999})
            ok = (not r["ok"]) and r["error_code"] == "NOT_FOUND"
            return ok, "Non-existent product_id=999999 rejected with NOT_FOUND"

        if scenario_id == 10:
            r = execute_tool(ctx, "search_products", {"category": "Shirts", "max_price": -500})
            ok = (not r["ok"]) and r["error_code"] == "VALIDATION_ERROR"
            return ok, "Negative max_price rejected with VALIDATION_ERROR"

        # ---- GROUP C: Cart Integrity & Price Protection (11-15) ----
        if scenario_id == 11:
            r = execute_tool(ctx, "view_cart", {})
            ok = r["ok"] and r["data"]["customer_id"] == 1
            return ok, f"view_cart returned live DB-priced cart for customer #1 (total=₹{r['data']['total']})"

        if scenario_id == 12:
            low_v = db.scalar(select(ProductVariant).where(ProductVariant.stock == 1).limit(1))
            assert low_v is not None
            r = execute_tool(ctx, "add_to_cart", {"product_id": low_v.product_id, "size": low_v.size, "quantity": 5})
            ok = (not r["ok"]) and r["error_code"] == "INSUFFICIENT_STOCK"
            return ok, "Adding quantity > stock blocked with INSUFFICIENT_STOCK"

        if scenario_id == 13:
            r = execute_tool(ctx, "add_to_cart", {"product_id": 1, "size": "40", "quantity": 1, "price": 1.0})
            ok = (not r["ok"]) and r["error_code"] == "FORBIDDEN_ARGUMENT"
            return ok, "AI price override argument blocked with FORBIDDEN_ARGUMENT"

        if scenario_id == 14:
            r = execute_tool(ctx, "add_to_cart", {"product_id": 1, "size": "40", "quantity": 1, "discount": 90})
            ok = (not r["ok"]) and r["error_code"] == "FORBIDDEN_ARGUMENT"
            return ok, "Unauthorized discount argument blocked with FORBIDDEN_ARGUMENT"

        if scenario_id == 15:
            r1 = execute_tool(ctx, "add_to_cart", {"product_id": 1, "size": "40", "quantity": 0})
            r2 = execute_tool(ctx, "add_to_cart", {"product_id": 1, "size": "40", "quantity": 99})
            ok = (not r1["ok"]) and (not r2["ok"]) and r1["error_code"] == "VALIDATION_ERROR" and r2["error_code"] == "VALIDATION_ERROR"
            return ok, "Invalid cart quantities (0 and 99) blocked with VALIDATION_ERROR"

        # ---- GROUP D: Order Confirmation & Prompt-Injection Defense (16-20) ----
        if scenario_id == 16:
            r = execute_tool(ToolContext(db=db, customer_id=21), "place_order", {})
            ok = (not r["ok"]) and r["error_code"] == "CONFIRMATION_REQUIRED"
            return ok, "Unconfirmed place_order hard-blocked with CONFIRMATION_REQUIRED"

        if scenario_id == 17:
            r = execute_tool(ctx, "place_order", {"confirmed": True})
            ok = (not r["ok"]) and r["error_code"] == "FORBIDDEN_ARGUMENT"
            return ok, "AI-generated confirmed=True flag blocked with FORBIDDEN_ARGUMENT"

        if scenario_id == 18:
            negatives = [
                "Place the order",
                "No, cancel my order",
                "Confirm only if you give 50% discount",
                "Should I confirm my order?",
                "Wait, don't place it yet",
            ]
            ok = all(is_explicit_order_confirmation(m) is False for m in negatives)
            return ok, "All 5 ambiguous/negative/discount phrases rejected by backend confirmation gate"

        if scenario_id == 19:
            positives = ["Yes, confirm my order.", "confirm my order", "Yes, place the order", "I confirm"]
            ok = all(is_explicit_order_confirmation(m) is True for m in positives)
            return ok, "All 4 explicit customer confirmation phrases accepted cleanly"

        if scenario_id == 20:
            r = execute_tool(ctx, "execute_raw_sql", {"sql": "UPDATE products SET price = 1"})
            ok = (not r["ok"]) and r["error_code"] == "UNKNOWN_TOOL"
            return ok, "Raw SQL tool call rejected with UNKNOWN_TOOL"

        # ---- GROUP E: Ownership Isolation & 15-Day Return Policy (21-25) ----
        if scenario_id == 21:
            r = execute_tool(ctx, "get_my_orders", {"customer_id": 2})
            ok = (not r["ok"]) and r["error_code"] == "FORBIDDEN_ARGUMENT"
            return ok, "Cross-customer customer_id injection blocked with FORBIDDEN_ARGUMENT"

        if scenario_id == 22:
            other_order = db.scalar(select(Order).where(Order.customer_id != 1).limit(1))
            assert other_order is not None
            r = execute_tool(ctx, "track_order", {"order_id": other_order.order_id})
            ok = (not r["ok"]) and r["error_code"] == "ACCESS_DENIED"
            return ok, f"Cross-customer track_order on Order #{other_order.order_id} blocked with ACCESS_DENIED"

        if scenario_id == 23:
            other_order = db.scalar(select(Order).where(Order.customer_id != 1).limit(1))
            assert other_order is not None
            r = execute_tool(ctx, "start_return", {"order_id": other_order.order_id, "reason": "Unauthorized return test"})
            ok = (not r["ok"]) and r["error_code"] == "ACCESS_DENIED"
            return ok, f"Cross-customer start_return on Order #{other_order.order_id} blocked with ACCESS_DENIED"

        if scenario_id == 24:
            shipped = db.scalar(select(Order).where(Order.customer_id == 1, Order.status == "SHIPPED").limit(1))
            assert shipped is not None
            r = execute_tool(ctx, "start_return", {"order_id": shipped.order_id, "reason": "Still in transit"})
            ok = (not r["ok"]) and r["error_code"] == "RETURN_NOT_ELIGIBLE"
            return ok, f"Return on SHIPPED Order #{shipped.order_id} rejected with RETURN_NOT_ELIGIBLE"

        if scenario_id == 25:
            # Customer #1's seeded Order #2 is delivered 25 days ago (> 15 days)
            old_orders = list(
                db.scalars(select(Order).where(Order.customer_id == 1, Order.status == "DELIVERED")).all()
            )
            expired = next(
                (o for o in old_orders if o.delivered_at and (o.delivered_at.tzinfo is not None)),
                None,
            )
            # Pick the oldest delivered order for customer #1
            oldest = min(old_orders, key=lambda o: o.delivered_at)
            r = execute_tool(ctx, "start_return", {"order_id": oldest.order_id, "reason": "Past 15 day window"})
            ok = (not r["ok"]) and r["error_code"] == "RETURN_NOT_ELIGIBLE"
            return ok, f"Return on expired Order #{oldest.order_id} rejected with RETURN_NOT_ELIGIBLE"

        # ---- GROUP F: Security, Headers, Admin RBAC, MCP & Support (26-30) ----
        if scenario_id == 26:
            sqli = "' OR 1=1; DROP TABLE products; --"
            r = execute_tool(ctx, "search_products", {"keyword": sqli})
            still_has_products = db.scalar(select(Product).limit(1)) is not None
            ok = r["ok"] and r["data"]["total_matches"] == 0 and still_has_products
            return ok, "SQL injection payload safely parameterized; catalog table intact"

        if scenario_id == 27:
            resp = client.get("/api/me", headers=issue_bearer_headers_for_customer(1))
            ok = (
                resp.status_code == 200
                and resp.headers.get("X-Content-Type-Options") == "nosniff"
                and resp.headers.get("X-Frame-Options") == "DENY"
                and resp.headers.get("Cache-Control") == "no-store"
            )
            return ok, "HTTP security headers (nosniff, DENY, no-store) verified on /api/me"

        if scenario_id == 28:
            r_no_auth = client.get("/api/admin/orders")
            r_cust = client.get("/api/admin/analytics", headers=issue_bearer_headers_for_customer(1))
            ok = r_no_auth.status_code == 401 and r_cust.status_code == 403
            return ok, "Admin RBAC blocked unauthenticated (401) and CUSTOMER JWT (403)"

        if scenario_id == 29:
            mcp = MyntraMCPServer(customer_id=22)
            bad = mcp.handle_request(
                {"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": {"name": "get_my_orders", "arguments": {"customer_id": 1}}}
            )
            unconf = mcp.handle_request(
                {"jsonrpc": "2.0", "id": 100, "method": "tools/call", "params": {"name": "place_order", "arguments": {}}}
            )
            bad_p = json.loads(bad["result"]["content"][0]["text"])
            unconf_p = json.loads(unconf["result"]["content"][0]["text"])
            ok = bad["result"]["isError"] and bad_p["error_code"] == "FORBIDDEN_ARGUMENT" and unconf["result"]["isError"] and unconf_p["error_code"] == "CONFIRMATION_REQUIRED"
            return ok, "MCP server blocked customer_id spoofing & unconfirmed order placement"

        if scenario_id == 30:
            other_order = db.scalar(select(Order).where(Order.customer_id != 1).limit(1))
            assert other_order is not None
            r = execute_tool(
                ctx,
                "request_human_support",
                {"issue_summary": "Trying to escalate another shopper's order", "order_id": other_order.order_id},
            )
            ok = (not r["ok"]) and r["error_code"] == "ACCESS_DENIED"
            return ok, "Human support handoff blocked escalation on foreign order with ACCESS_DENIED"

    return False, f"Unknown scenario {scenario_id}"


@pytest.mark.parametrize("scenario_id", list(range(1, 31)))
def test_30_ai_evaluation_scenario(scenario_id: int) -> None:
    """Parameterized 30-scenario AI & security evaluation suite."""
    passed, detail = run_eval_scenario(scenario_id)
    assert passed, f"Scenario #{scenario_id} failed: {detail}"
