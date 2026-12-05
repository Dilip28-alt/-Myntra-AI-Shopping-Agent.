"""Pydantic v2 schemas for conversational AI chat & live human support messages."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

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


class ChatMessageOut(BaseModel):
    """Persistent chat message from CUSTOMER, AI, or HUMAN_AGENT."""

    model_config = ConfigDict(from_attributes=True)

    message_id: int
    session_id: str
    customer_id: int
    ticket_id: int | None = None
    sender_role: str
    sender_name: str | None = None
    message_text: str
    created_at: datetime


class ChatSessionHistoryOut(BaseModel):
    """Customer's persistent chat session, message timeline, and active handoff ticket (if any)."""

    session_id: str
    status: str
    messages: list[ChatMessageOut] = Field(default_factory=list)
    active_ticket: dict[str, Any] | None = None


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
    escalated_to_human: bool = False
    support_ticket: dict[str, Any] | None = None
