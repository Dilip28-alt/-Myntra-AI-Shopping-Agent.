"""
FastAPI dependencies for database sessions and authenticated customer context.

Development Authentication Notice (Documented Limitation for Phase 1):
- For Phase 1 development and automated testing, requests are authenticated via
  the optional `X-Customer-Id` HTTP header, defaulting to sample customer #1
  (`Aarav Sharma`, `aarav.sharma@example.com`).
- IMPORTANT: This is a development-only shortcut so you can test the full shopping
  flow locally without building a login/signup system yet. In production, this
  dependency would validate a signed JWT / OAuth2 bearer token or HTTP-only session
  cookie and derive `customer_id` exclusively from verified session claims.
- Even in development mode, customer identity ALWAYS comes from this backend
  dependency — NEVER from AI tool arguments or request bodies.
"""

from __future__ import annotations

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import Customer
from backend.app.repositories.order_repo import get_customer_by_id
from backend.app.tools.shopping_tools import ToolContext
from backend.app.utils.exceptions import NotFoundError, ValidationError

DEFAULT_DEV_CUSTOMER_ID = 1


def get_current_customer(
    db: Session = Depends(get_db),
    x_customer_id: int | None = Header(default=None, alias="X-Customer-Id"),
) -> Customer:
    """Resolve the currently authenticated customer from backend request headers."""
    customer_id = x_customer_id if x_customer_id is not None else DEFAULT_DEV_CUSTOMER_ID
    if customer_id <= 0:
        raise ValidationError("Invalid authenticated customer ID.")

    customer = get_customer_by_id(db, customer_id)
    if customer is None:
        raise NotFoundError(f"Authenticated customer {customer_id} does not exist.")
    return customer


def get_tool_context(
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> ToolContext:
    """Build a trusted `ToolContext` bound to the authenticated customer."""
    return ToolContext(db=db, customer_id=current_customer.customer_id)
