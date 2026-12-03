"""Authenticated customer profile endpoint (returns ONLY the logged-in customer)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.app.api.dependencies import get_current_customer
from backend.app.models import Customer
from backend.app.schemas.shopping import CustomerOut

router = APIRouter(prefix="/api", tags=["Customer"])


@router.get("/me", response_model=CustomerOut, summary="Get currently authenticated customer")
def get_me(current_customer: Customer = Depends(get_current_customer)) -> CustomerOut:
    """Return ONLY the authenticated customer's profile (never exposes other customers)."""
    return CustomerOut.model_validate(current_customer)
