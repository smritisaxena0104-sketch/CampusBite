"""SQLAlchemy model registry and public model imports."""

from backend.app.db.base import Base
from backend.app.models.admin_reminder import AdminReminder
from backend.app.models.enums import (
    FulfillmentType,
    OrderStatus,
    PaymentEntryStatus,
    PaymentEntryType,
    ReminderStatus,
    UserRole,
)
from backend.app.models.menu import MenuItem
from backend.app.models.order import Order, OrderItem
from backend.app.models.payment_ledger import PaymentLedger
from backend.app.models.restaurant import Restaurant
from backend.app.models.review import Review
from backend.app.models.user import User

metadata = Base.metadata

__all__ = [
    "AdminReminder",
    "Base",
    "FulfillmentType",
    "MenuItem",
    "Order",
    "OrderItem",
    "OrderStatus",
    "PaymentEntryStatus",
    "PaymentEntryType",
    "PaymentLedger",
    "ReminderStatus",
    "Restaurant",
    "Review",
    "User",
    "UserRole",
    "metadata",
]
