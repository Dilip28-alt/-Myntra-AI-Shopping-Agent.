"""Authenticated shopping cart API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_customer
from backend.app.database import get_db
from backend.app.models import Customer
from backend.app.schemas.shopping import (
    AddToCartRequest,
    CartOut,
    CartStockValidationOut,
    UpdateCartItemRequest,
)
from backend.app.services.cart_service import (
    add_to_cart_service,
    clear_cart_service,
    remove_from_cart_service,
    update_cart_item_quantity_service,
    validate_cart_stock_service,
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


@router.patch("/items/{cart_item_id}", response_model=CartOut, summary="Update cart item quantity")
def update_cart_item_endpoint(
    cart_item_id: int,
    payload: UpdateCartItemRequest,
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> CartOut:
    return update_cart_item_quantity_service(
        db,
        customer_id=current_customer.customer_id,
        cart_item_id=cart_item_id,
        quantity=payload.quantity,
    )


@router.delete("", response_model=CartOut, summary="Clear all items from authenticated customer's cart")
def clear_cart_endpoint(
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> CartOut:
    return clear_cart_service(db, customer_id=current_customer.customer_id)


@router.get(
    "/validate-stock",
    response_model=CartStockValidationOut,
    summary="Validate every item in cart against live PostgreSQL stock",
)
def validate_cart_stock_endpoint(
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> CartStockValidationOut:
    return validate_cart_stock_service(db, customer_id=current_customer.customer_id)
