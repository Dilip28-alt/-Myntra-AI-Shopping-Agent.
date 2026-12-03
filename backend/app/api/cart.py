"""Authenticated shopping cart API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_customer
from backend.app.database import get_db
from backend.app.models import Customer
from backend.app.schemas.shopping import AddToCartRequest, CartOut
from backend.app.services.cart_service import (
    add_to_cart_service,
    remove_from_cart_service,
    view_cart_service,
)

router = APIRouter(prefix="/api/cart", tags=["Cart"])


@router.get("", response_model=CartOut, summary="View authenticated customer's cart")
def view_cart_endpoint(
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> CartOut:
    return view_cart_service(db, customer_id=current_customer.customer_id)


@router.post("/items", response_model=CartOut, summary="Add a product variant to cart")
def add_to_cart_endpoint(
    payload: AddToCartRequest,
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> CartOut:
    return add_to_cart_service(
        db,
        customer_id=current_customer.customer_id,
        product_id=payload.product_id,
        size=payload.size,
        quantity=payload.quantity,
    )


@router.delete("/items/{cart_item_id}", response_model=CartOut, summary="Remove an item from cart")
def remove_cart_item_endpoint(
    cart_item_id: int,
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> CartOut:
    return remove_from_cart_service(
        db,
        customer_id=current_customer.customer_id,
        cart_item_id=cart_item_id,
    )
