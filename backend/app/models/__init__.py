"""
Central export of all SQLAlchemy ORM models.

Importing `backend.app.models` ensures every table definition is registered
with `Base.metadata` before calling `Base.metadata.create_all(...)`.
"""

from backend.app.models.cart import Cart, CartItem
from backend.app.models.customer import Customer
from backend.app.models.notification import (
    VALID_DELIVERY_STATUSES,
    VALID_EMAIL_EVENTS,
    EmailNotification,
)
from backend.app.models.order import (
    VALID_ORDER_STATUSES,
    VALID_RETURN_STATUSES,
    Order,
    OrderItem,
    ReturnRequest,
)
from backend.app.models.pending_checkout import VALID_CHECKOUT_STATUSES, PendingCheckout
from backend.app.models.product import VALID_CATEGORIES, Product, ProductVariant
from backend.app.models.support import (
    VALID_TICKET_PRIORITIES,
    VALID_TICKET_STATUSES,
    ChatLog,
    SupportTicket,
)

__all__ = [
    "Product",
    "ProductVariant",
    "Customer",
    "Cart",
    "CartItem",
    "Order",
    "OrderItem",
    "ReturnRequest",
    "PendingCheckout",
    "EmailNotification",
    "ChatLog",
    "SupportTicket",
    "VALID_CATEGORIES",
    "VALID_ORDER_STATUSES",
    "VALID_RETURN_STATUSES",
    "VALID_CHECKOUT_STATUSES",
    "VALID_EMAIL_EVENTS",
    "VALID_DELIVERY_STATUSES",
    "VALID_TICKET_PRIORITIES",
    "VALID_TICKET_STATUSES",
]
