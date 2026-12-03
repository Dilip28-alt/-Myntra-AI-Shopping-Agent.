"""Pydantic v2 request and response schemas for the Myntra Shopping API."""

from backend.app.schemas.shopping import (
    AddToCartRequest,
    CartItemOut,
    CartOut,
    CheckoutSummaryOut,
    ConfirmCheckoutRequest,
    CustomerOut,
    MyOrdersOut,
    OrderItemOut,
    OrderOut,
    ProductDetailOut,
    ProductSearchItem,
    ProductSearchResponse,
    ReturnOut,
    StartReturnRequest,
    VariantOut,
)

__all__ = [
    "VariantOut",
    "ProductSearchItem",
    "ProductSearchResponse",
    "ProductDetailOut",
    "AddToCartRequest",
    "CartItemOut",
    "CartOut",
    "CheckoutSummaryOut",
    "ConfirmCheckoutRequest",
    "OrderItemOut",
    "ReturnOut",
    "OrderOut",
    "MyOrdersOut",
    "StartReturnRequest",
    "CustomerOut",
]
