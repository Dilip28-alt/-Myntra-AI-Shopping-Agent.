"""
Pydantic v2 schemas defining clean input validation and JSON responses.

Security note:
- Request schemas (`AddToCartRequest`, `StartReturnRequest`, `ConfirmCheckoutRequest`)
  NEVER include `customer_id`, `price`, or `stock` fields.
- Customer identity always comes from the authenticated backend dependency,
  and prices/stock always come from PostgreSQL.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    customer_id: int
    name: str
    email: str
    phone: str
    city: str
    delivery_address: str
    role: str = "CUSTOMER"


class VariantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    variant_id: int
    size: str
    stock: int
    in_stock: bool


class ProductSearchItem(BaseModel):
    product_id: int
    name: str
    brand: str
    category: str
    price: Decimal
    colour: str
    image_url: str | None = None
    available_sizes: list[VariantOut]


class ProductSearchResponse(BaseModel):
    total_matches: int
    filters_applied: dict[str, str | float | None]
    products: list[ProductSearchItem]


class ProductDetailOut(BaseModel):
    product_id: int
    name: str
    brand: str
    category: str
    price: Decimal
    colour: str
    description: str
    image_url: str | None = None
    created_at: datetime
    available_sizes: list[VariantOut]


class AddToCartRequest(BaseModel):
    product_id: int = Field(..., gt=0, description="Official product ID from PostgreSQL")
    size: str = Field(..., min_length=1, max_length=20, description="Selected size")
    quantity: int = Field(default=1, gt=0, le=10, description="Number of units to add")


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(..., gt=0, le=10, description="New desired quantity (1 to 10)")


class StockValidationIssue(BaseModel):
    cart_item_id: int
    product_id: int
    product_name: str
    size: str
    requested_quantity: int
    available_stock: int
    message: str


class CartStockValidationOut(BaseModel):
    customer_id: int
    is_valid: bool
    item_count: int
    issues: list[StockValidationIssue]


class CartItemOut(BaseModel):
    cart_item_id: int
    product_id: int
    name: str
    brand: str
    colour: str
    size: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    available_stock: int
    image_url: str | None = None


class CartOut(BaseModel):
    cart_id: int | None = None
    customer_id: int
    item_count: int
    total_quantity: int
    total: Decimal
    items: list[CartItemOut]


class CheckoutSummaryOut(BaseModel):
    checkout_id: int
    confirmation_token: str
    status: str
    customer_id: int
    delivery_address: str
    expected_total: Decimal
    expires_at: datetime
    customer_confirmed_at: datetime | None = None
    items: list[CartItemOut]
    message: str


class ConfirmCheckoutRequest(BaseModel):
    confirmation_token: str = Field(..., min_length=8, description="Token from pending checkout")


class OrderItemOut(BaseModel):
    order_item_id: int
    product_id: int
    product_name: str
    brand: str
    colour: str
    size: str
    quantity: int
    price: Decimal
    line_total: Decimal


class ReturnOut(BaseModel):
    return_id: int
    order_id: int
    reason: str
    status: str
    created_at: datetime


class OrderOut(BaseModel):
    order_id: int
    customer_id: int
    status: str
    total: Decimal
    delivery_address: str
    created_at: datetime
    delivered_at: datetime | None = None
    items: list[OrderItemOut]
    return_request: ReturnOut | None = None


class MyOrdersOut(BaseModel):
    customer_id: int
    total_orders: int
    orders: list[OrderOut]


class StartReturnRequest(BaseModel):
    order_id: int = Field(..., gt=0, description="Order ID to return")
    reason: str = Field(..., min_length=5, max_length=500, description="Reason for return")


class ReturnReasonBody(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500, description="Reason for return")


class CheckoutCancelledOut(BaseModel):
    cancelled: bool
    message: str


class TrackingStepOut(BaseModel):
    step: str
    label: str
    completed: bool
    current: bool


class ReturnEligibilityOut(BaseModel):
    order_id: int
    eligible: bool
    reason: str
    return_window_days: int
    days_since_delivery: int | None = None
    days_remaining: int | None = None
    existing_return: ReturnOut | None = None


class OrderTrackingOut(BaseModel):
    order_id: int
    customer_id: int
    status: str
    total: Decimal
    delivery_address: str
    created_at: datetime
    delivered_at: datetime | None = None
    estimated_delivery: datetime | None = None
    can_cancel: bool
    timeline: list[TrackingStepOut]
    return_eligibility: ReturnEligibilityOut
    items: list[OrderItemOut]
    return_request: ReturnOut | None = None
