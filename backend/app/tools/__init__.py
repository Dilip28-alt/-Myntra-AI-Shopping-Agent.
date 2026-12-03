"""Reusable backend shopping tool functions used by both FastAPI and the Day 3 AI agent."""

from backend.app.tools.shopping_tools import (
    TOOL_REGISTRY,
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

__all__ = [
    "ToolContext",
    "TOOL_REGISTRY",
    "execute_tool",
    "search_products",
    "get_product",
    "add_to_cart",
    "view_cart",
    "prepare_checkout",
    "place_order",
    "track_order",
    "start_return",
    "get_my_orders",
]
