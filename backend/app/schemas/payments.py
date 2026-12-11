from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.models.enums import PaymentEntryType, PaymentEntryStatus


class PaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DummyPaymentOutcome(str, Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class DummyPaymentRequest(PaymentRequest):
    outcome: DummyPaymentOutcome = DummyPaymentOutcome.SUCCEEDED


class RefundRequest(PaymentRequest):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A refund reason is required")
        return value


class RefundDecision(str, Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class RefundProcessRequest(PaymentRequest):
    status: RefundDecision


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    entry_type: PaymentEntryType
    status: PaymentEntryStatus
    amount: Decimal
    currency: str
    provider_reference: str | None
    reason: str | None
    created_at: datetime
    updated_at: datetime


class PaymentPage(BaseModel):
    items: list[PaymentResponse]
    page: int
    page_size: int
    total: int
