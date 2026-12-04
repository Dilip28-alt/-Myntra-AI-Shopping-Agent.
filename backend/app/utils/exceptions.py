"""
Domain-specific exceptions for the shopping backend.

Why custom exceptions help beginners and clean architecture:
- Services raise clear, meaningful Python exceptions (e.g. `InsufficientStockError`,
  `OrderConfirmationRequiredError`, `ReturnNotEligibleError`).
- FastAPI maps each exception to the exact HTTP status code (400, 403, 404, 409)
  in one central place (`main.py`), while the AI agent tools in Day 3 can catch
  the same exceptions and explain them naturally to the customer.
"""

from __future__ import annotations


class ShoppingAppError(Exception):
    """Base exception for all shopping business-rule errors."""

    status_code: int = 400
    error_code: str = "SHOPPING_ERROR"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(ShoppingAppError):
    """Raised when a requested product, variant, customer, or order does not exist."""

    status_code = 404
    error_code = "NOT_FOUND"


class AuthenticationError(ShoppingAppError):
    """Raised when credentials are invalid, missing, expired, or logged out."""

    status_code = 401
    error_code = "UNAUTHORIZED"


class AccessDeniedError(ShoppingAppError):
    """Raised when a customer attempts to access or modify another customer's resource."""

    status_code = 403
    error_code = "ACCESS_DENIED"


class ConflictError(ShoppingAppError):
    """Raised on duplicate unique resources such as an already-registered email."""

    status_code = 409
    error_code = "CONFLICT"


class ValidationError(ShoppingAppError):
    """Raised when input arguments violate business validation rules."""

    status_code = 400
    error_code = "VALIDATION_ERROR"


class InsufficientStockError(ShoppingAppError):
    """Raised when requested quantity exceeds live database stock."""

    status_code = 409
    error_code = "INSUFFICIENT_STOCK"


class EmptyCartError(ShoppingAppError):
    """Raised when checkout or order placement is attempted on an empty cart."""

    status_code = 400
    error_code = "EMPTY_CART"


class OrderConfirmationRequiredError(ShoppingAppError):
    """Raised when `place_order` is called without verified customer confirmation."""

    status_code = 409
    error_code = "CONFIRMATION_REQUIRED"


class ReturnNotEligibleError(ShoppingAppError):
    """Raised when an order violates return policy rules (not delivered, >15 days, or duplicate)."""

    status_code = 400
    error_code = "RETURN_NOT_ELIGIBLE"
