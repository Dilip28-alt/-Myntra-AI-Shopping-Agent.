"""
Day 5 Model Context Protocol (MCP) Server for Myntra AI Shopping Agent.

Implements the official MCP JSON-RPC 2.0 protocol over `stdio` so external AI
clients (such as Claude Desktop, Antigravity, or custom MCP hosts) can discover
and invoke our authenticated PostgreSQL shopping & email tools safely.

Supported MCP Methods:
- `initialize`
- `notifications/initialized`
- `ping`
- `tools/list`
- `tools/call`
- `resources/list`
- `resources/read`

Security Guarantees (Identical to FastAPI):
- Customer identity comes strictly from the server-side `MCP_CUSTOMER_ID`
  environment variable (default: 1 in dev), NEVER from MCP tool arguments.
- All shopping calls run through `execute_tool(ctx, name, args)` which blocks
  forbidden parameters (`customer_id`, `price`, `discount`, `stock`, `confirmed`).
- Order placement requires backend-verified `pending_checkouts` confirmation.

Run directly via stdio:
    python mcp_server/server.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

# Ensure repository root is on sys.path when launched by Claude Desktop or CLI
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import create_session
from backend.app.models.product import VALID_CATEGORIES
from backend.app.services.email_service import (
    list_customer_notifications,
    process_inbound_return_email,
)
from backend.app.tools.shopping_tools import ToolContext, execute_tool
from backend.app.utils.exceptions import ShoppingAppError

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {
    "name": "myntra-ai-shopping-agent-mcp",
    "version": "1.0.0",
}

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_products",
        "description": "Search real Myntra products in PostgreSQL with live per-size stock.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "description": "Shirts, T-Shirts, Jeans, Shoes, Dresses, Accessories"},
                "colour": {"type": "string", "description": "Colour e.g. Black, Blue, White"},
                "size": {"type": "string", "description": "Size e.g. 40, M, UK 9, One Size"},
                "max_price": {"type": "number", "description": "Maximum price in INR"},
                "brand": {"type": "string", "description": "Optional brand name"},
                "keyword": {"type": "string", "description": "Optional keyword e.g. formal, running"},
            },
        },
    },
    {
        "name": "get_product",
        "description": "Get complete details and live per-size stock for a product ID.",
        "inputSchema": {
            "type": "object",
            "properties": {"product_id": {"type": "integer"}},
            "required": ["product_id"],
        },
    },
    {
        "name": "add_to_cart",
        "description": "Add a product variant to the authenticated customer's shopping cart.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "product_id": {"type": "integer"},
                "size": {"type": "string"},
                "quantity": {"type": "integer", "default": 1},
            },
            "required": ["product_id", "size"],
        },
    },
    {
        "name": "view_cart",
        "description": "View the authenticated customer's cart with official database prices.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "validate_cart_stock",
        "description": "Validate every item in the customer's cart against live PostgreSQL stock.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "prepare_checkout",
        "description": "Create a pending checkout summary awaiting explicit customer confirmation.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "place_order",
        "description": "Place an order ONLY AFTER explicit backend-verified customer confirmation.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "track_order",
        "description": "Track an order owned by the authenticated customer (timeline + return eligibility).",
        "inputSchema": {
            "type": "object",
            "properties": {"order_id": {"type": "integer"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "check_return_eligibility",
        "description": "Check 15-day return eligibility for an order owned by the authenticated customer.",
        "inputSchema": {
            "type": "object",
            "properties": {"order_id": {"type": "integer"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "start_return",
        "description": "Initiate a return request for an eligible delivered order within 15 days.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "order_id": {"type": "integer"},
                "reason": {"type": "string"},
            },
            "required": ["order_id", "reason"],
        },
    },
    {
        "name": "get_my_orders",
        "description": "List all orders belonging to the authenticated customer.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_email_notifications",
        "description": "List automated order, shipping, and return email notifications for the customer.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "process_return_email",
        "description": "Process an inbound customer return email and send an automated reply.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sender_email": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["sender_email", "subject", "body"],
        },
    },
]

MCP_RESOURCES: list[dict[str, Any]] = [
    {
        "uri": "myntra://catalog/categories",
        "name": "Catalog Categories",
        "description": "Official Myntra AI Shopping Agent product categories.",
        "mimeType": "application/json",
    },
    {
        "uri": "myntra://policy/returns",
        "name": "15-Day Return & Order Policy",
        "description": "Official return eligibility, cancellation, and checkout safety rules.",
        "mimeType": "application/json",
    },
]


class MyntraMCPServer:
    """JSON-RPC 2.0 MCP server handler bound to an authenticated server-side customer context."""

    def __init__(self, customer_id: int | None = None) -> None:
        self.customer_id = self._resolve_customer_id(customer_id)

    @staticmethod
    def _resolve_customer_id(explicit_id: int | None) -> int:
        if explicit_id is not None:
            return int(explicit_id)
        env_email = os.getenv("MCP_CUSTOMER_EMAIL", "").strip().lower()
        if env_email:
            from sqlalchemy import func, select
            from backend.app.models import Customer

            with create_session() as db:
                cust = db.scalar(select(Customer).where(func.lower(Customer.email) == env_email))
                if cust is not None:
                    return cust.customer_id
        return int(os.getenv("MCP_CUSTOMER_ID", "1"))

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Process a single JSON-RPC 2.0 MCP message and return a JSON-RPC response."""
        req_id = request.get("id")
        method = request.get("method", "")
        params = request.get("params") or {}

        # Notifications do not expect a JSON-RPC response
        if method.startswith("notifications/"):
            return None

        try:
            if method == "initialize":
                client_proto = str(params.get("protocolVersion") or PROTOCOL_VERSION)
                result = {
                    "protocolVersion": client_proto,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": SERVER_INFO,
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": MCP_TOOLS}
            elif method == "tools/call":
                result = self._handle_tool_call(
                    name=params.get("name", ""),
                    arguments=params.get("arguments") or {},
                )
            elif method == "resources/list":
                result = {"resources": MCP_RESOURCES}
            elif method == "resources/read":
                result = self._handle_resource_read(uri=params.get("uri", ""))
            elif method == "prompts/list":
                result = {"prompts": []}
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }

            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": str(exc)},
            }

    def _handle_tool_call(self, *, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        with create_session() as db:
            if name == "list_email_notifications":
                items = [n.model_dump(mode="json") for n in list_customer_notifications(db, self.customer_id)]
                payload = {"ok": True, "tool": name, "data": {"notifications": items}}
            elif name == "process_return_email":
                try:
                    res = process_inbound_return_email(
                        db,
                        sender_email=str(arguments.get("sender_email", "")),
                        subject=str(arguments.get("subject", "")),
                        body=str(arguments.get("body", "")),
                    )
                    payload = {"ok": True, "tool": name, "data": res.model_dump(mode="json")}
                except ShoppingAppError as exc:
                    payload = {"ok": False, "tool": name, "error_code": exc.error_code, "error": exc.message}
            else:
                ctx = ToolContext(db=db, customer_id=self.customer_id)
                payload = execute_tool(ctx, name, arguments)

        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(payload, indent=2, default=str),
                }
            ],
            "isError": not payload.get("ok", False),
        }

    def _handle_resource_read(self, *, uri: str) -> dict[str, Any]:
        if uri == "myntra://catalog/categories":
            content = json.dumps({"categories": list(VALID_CATEGORIES)}, indent=2)
        elif uri == "myntra://policy/returns":
            content = json.dumps(
                {
                    "return_window_days": 15,
                    "return_rules": [
                        "Order must belong to the authenticated customer.",
                        "Order status must be DELIVERED.",
                        "Return must be requested within 15 days of delivery.",
                        "Only one return request is allowed per order.",
                    ],
                    "checkout_rules": [
                        "Explicit backend-verified customer confirmation is mandatory.",
                        "Prices come exclusively from PostgreSQL.",
                        "Stock updates use row-level locking + atomic conditional SQL.",
                    ],
                },
                indent=2,
            )
        else:
            raise ValueError(f"Unknown MCP resource URI: {uri}")

        return {
            "contents": [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": content,
                }
            ]
        }


def run_stdio_server() -> None:
    """Run the MCP server reading newline-delimited JSON-RPC messages from stdin."""
    # Force UTF-8 on Windows so ₹ symbols and Unicode product names never fail stdio I/O
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    server = MyntraMCPServer()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue

        resp = server.handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    run_stdio_server()
