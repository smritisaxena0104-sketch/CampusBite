from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.app.models.enums import FulfillmentType, OrderStatus


class OrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CartItemRequest(OrderRequest):
    menu_item_id: UUID
    quantity: int = Field(ge=1, le=100)


class OrderCreateRequest(OrderRequest):
    items: list[CartItemRequest] = Field(min_length=1, max_length=50)
    fulfillment_type: FulfillmentType = FulfillmentType.DELIVERY
    delivery_address: str | None = Field(default=None, max_length=300)
    special_instructions: str | None = Field(default=None, max_length=2000)

    @field_validator("items")
    @classmethod
    def reject_duplicate_items(
        cls,
        items: list[CartItemRequest],
    ) -> list[CartItemRequest]:
        item_ids = [item.menu_item_id for item in items]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("Each menu item may appear only once in an order")
        return items

    @field_validator("delivery_address", "special_instructions")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def validate_fulfillment_address(self) -> "OrderCreateRequest":
        if self.fulfillment_type == FulfillmentType.DELIVERY and not self.delivery_address:
            raise ValueError("A delivery address is required for delivery orders")
        if (
            self.fulfillment_type == FulfillmentType.PICKUP
            and self.delivery_address is not None
        ):
            raise ValueError("Pickup orders must not include a delivery address")
        return self


class OrderStatusUpdateRequest(OrderRequest):
    status: OrderStatus


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    menu_item_id: UUID | None
    item_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    created_at: datetime


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID
    restaurant_id: UUID
    courier_id: UUID | None
    status: OrderStatus
    fulfillment_type: FulfillmentType
    delivery_address: str | None
    special_instructions: str | None
    currency: str
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal
    placed_at: datetime
    updated_at: datetime
    items: list[OrderItemResponse]


class OrderPage(BaseModel):
    items: list[OrderResponse]
    page: int
    page_size: int
    total: int


class DeliveryPartnerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str


class DeliveryPartnerPage(BaseModel):
    items: list[DeliveryPartnerResponse]
    page: int
    page_size: int
    total: int
