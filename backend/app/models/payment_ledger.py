import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base
from backend.app.models.enums import PaymentEntryStatus, PaymentEntryType, enum_type

if TYPE_CHECKING:
    from backend.app.models.order import Order
    from backend.app.models.user import User


class PaymentLedger(Base):
    __tablename__ = "payment_ledger"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_payment_ledger_amount_positive"),
        Index(
            "uq_payment_ledger_single_charge_per_order",
            "order_id",
            unique=True,
            postgresql_where=text("entry_type = 'charge'"),
            sqlite_where=text("entry_type = 'charge'"),
        ),
        Index(
            "uq_payment_ledger_single_pending_refund_per_order",
            "order_id",
            unique=True,
            postgresql_where=text("entry_type = 'refund' AND status = 'pending'"),
            sqlite_where=text("entry_type = 'refund' AND status = 'pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    entry_type: Mapped[PaymentEntryType] = mapped_column(
        enum_type(PaymentEntryType, "payment_entry_type"), nullable=False
    )
    status: Mapped[PaymentEntryStatus] = mapped_column(
        enum_type(PaymentEntryStatus, "payment_entry_status"),
        nullable=False,
        default=PaymentEntryStatus.PENDING,
        server_default=PaymentEntryStatus.PENDING.value,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR", server_default="INR")
    provider_reference: Mapped[str | None] = mapped_column(String(180), nullable=True, unique=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    order: Mapped["Order"] = relationship(back_populates="payment_entries")
    actor: Mapped["User | None"] = relationship(back_populates="payment_entries")
