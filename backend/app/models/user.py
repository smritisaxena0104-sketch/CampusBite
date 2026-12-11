import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base
from backend.app.models.enums import UserRole, enum_type

if TYPE_CHECKING:
    from backend.app.models.admin_reminder import AdminReminder
    from backend.app.models.order import Order
    from backend.app.models.payment_ledger import PaymentLedger
    from backend.app.models.restaurant import Restaurant


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(enum_type(UserRole, "user_role"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    restaurants: Mapped[list["Restaurant"]] = relationship(
        back_populates="owner", foreign_keys="Restaurant.owner_id"
    )
    customer_orders: Mapped[list["Order"]] = relationship(
        back_populates="customer", foreign_keys="Order.customer_id"
    )
    courier_orders: Mapped[list["Order"]] = relationship(
        back_populates="courier", foreign_keys="Order.courier_id"
    )
    payment_entries: Mapped[list["PaymentLedger"]] = relationship(back_populates="actor")
    created_reminders: Mapped[list["AdminReminder"]] = relationship(
        back_populates="created_by", foreign_keys="AdminReminder.created_by_user_id"
    )
    reminders: Mapped[list["AdminReminder"]] = relationship(
        back_populates="recipient", foreign_keys="AdminReminder.recipient_user_id"
    )
