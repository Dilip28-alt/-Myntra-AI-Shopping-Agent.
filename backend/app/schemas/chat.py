"""Pydantic v2 schemas for the conversational AI shopping chat endpoint."""

from __future__ import annotations

from pydantic import BaseModel, Field

from backend.app.schemas.shopping import (
    CartOut,
    CheckoutSummaryOut,
    OrderOut,
    ProductDetailOut,
    ProductSearchItem,
)


class ChatRequest(BaseModel):
    """Customer natural-language chat turn."""

    message: str = Field(..., min_length=1, max_length=2000, description="Customer message")
    session_id: str | None = Field(
        default=None,
        max_length=100,
        description="Optional conversation session ID for multi-turn memory",
    )


class ChatResponse(BaseModel):
    """Structured AI response pairing natural-language text with live PostgreSQL data."""

    session_id: str
    reply: str
    tool_calls_made: list[str] = Field(default_factory=list)
    products: list[ProductSearchItem] = Field(default_factory=list)
    selected_product: ProductDetailOut | None = None
    cart: CartOut | None = None
    pending_checkout: CheckoutSummaryOut | None = None
    placed_order: OrderOut | None = None
