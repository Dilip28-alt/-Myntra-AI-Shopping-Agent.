"""Authenticated checkout, order placement, order tracking, and return endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_customer
from backend.app.database import get_db
from backend.app.models import Customer
from backend.app.schemas.shopping import (
    CheckoutCancelledOut,
    CheckoutSummaryOut,
    ConfirmCheckoutRequest,
    MyOrdersOut,
    OrderOut,
    OrderTrackingOut,
    ReturnEligibilityOut,
    ReturnOut,
    ReturnReasonBody,
)
from backend.app.services.order_service import (
    cancel_order_service,
    cancel_pending_checkout_service,
    check_return_eligibility_service,
    confirm_checkout_service,
    get_my_orders_service,
    get_order_tracking_service,
    get_pending_checkout_service,
    initiate_checkout_service,
    place_order_service,
    start_return_service,
    track_order_service,
)

router = APIRouter(prefix="/api/orders", tags=["Orders & Returns"])


@router.post(
    "/checkout/initiate",
    response_model=CheckoutSummaryOut,
    summary="Step 1: Prepare order summary & pending checkout awaiting customer confirmation",
)
def initiate_checkout_endpoint(
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> CheckoutSummaryOut:
    return initiate_checkout_service(db, customer_id=current_customer.customer_id)


@router.get(
    "/checkout/pending",
    response_model=CheckoutSummaryOut | None,
    summary="Get active pending checkout state for authenticated customer",
)
def get_pending_checkout_endpoint(
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> CheckoutSummaryOut | None:
    return get_pending_checkout_service(db, customer_id=current_customer.customer_id)


@router.post(
    "/checkout/confirm",
    response_model=CheckoutSummaryOut,
    summary="Step 2: Explicit authenticated customer confirmation of pending checkout",
)
def confirm_checkout_endpoint(
    payload: ConfirmCheckoutRequest,
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> CheckoutSummaryOut:
    return confirm_checkout_service(
        db,
        customer_id=current_customer.customer_id,
        confirmation_token=payload.confirmation_token,
    )


@router.post(
    "/checkout/cancel",
    response_model=CheckoutCancelledOut,
    summary="Cancel an active pending checkout without deleting cart items",
)
def cancel_checkout_endpoint(
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> CheckoutCancelledOut:
    return cancel_pending_checkout_service(db, customer_id=current_customer.customer_id)


@router.post(
    "/place",
    response_model=OrderOut,
    summary="Step 3: Place order (fails unless backend pending checkout is explicitly confirmed)",
)
def place_order_endpoint(
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> OrderOut:
    return place_order_service(db, customer_id=current_customer.customer_id)


@router.get("", response_model=MyOrdersOut, summary="List authenticated customer's orders")
def get_my_orders_endpoint(
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> MyOrdersOut:
    return get_my_orders_service(db, customer_id=current_customer.customer_id)


@router.get("/{order_id}", response_model=OrderOut, summary="Track an order owned by the customer")
def track_order_endpoint(
    order_id: int,
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> OrderOut:
    return track_order_service(
        db,
        customer_id=current_customer.customer_id,
        order_id=order_id,
    )


@router.get(
    "/{order_id}/track",
    response_model=OrderTrackingOut,
    summary="Get full order tracking timeline, cancellation option, and return eligibility",
)
def order_tracking_timeline_endpoint(
    order_id: int,
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> OrderTrackingOut:
    return get_order_tracking_service(
        db,
        customer_id=current_customer.customer_id,
        order_id=order_id,
    )


@router.post(
    "/{order_id}/cancel",
    response_model=OrderOut,
    summary="Cancel a PLACED or CONFIRMED order and restore product stock",
)
def cancel_order_endpoint(
    order_id: int,
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> OrderOut:
    return cancel_order_service(
        db,
        customer_id=current_customer.customer_id,
        order_id=order_id,
    )


@router.get(
    "/{order_id}/return-eligibility",
    response_model=ReturnEligibilityOut,
    summary="Check whether a delivered order is within the 15-day return window",
)
def check_return_eligibility_endpoint(
    order_id: int,
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> ReturnEligibilityOut:
    return check_return_eligibility_service(
        db,
        customer_id=current_customer.customer_id,
        order_id=order_id,
    )


@router.post(
    "/{order_id}/return",
    response_model=ReturnOut,
    summary="Start a return request for a delivered order within 15 days",
)
def start_return_endpoint(
    order_id: int,
    payload: ReturnReasonBody,
    db: Session = Depends(get_db),
    current_customer: Customer = Depends(get_current_customer),
) -> ReturnOut:
    return start_return_service(
        db,
        customer_id=current_customer.customer_id,
        order_id=order_id,
        reason=payload.reason,
    )
