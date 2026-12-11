import re
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CatalogRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RestaurantFields(CatalogRequest):
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(min_length=1, max_length=180)
    description: str | None = Field(default=None, max_length=4000)
    address: str = Field(min_length=1, max_length=300)
    phone: str | None = Field(default=None, max_length=32)

    @field_validator("name", "address")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field must not be blank")
        return value

    @field_validator("slug")
    @classmethod
    def normalize_slug(cls, value: str) -> str:
        slug = value.strip().casefold()
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            raise ValueError("Slug must contain lowercase letters, numbers, and single hyphens")
        return slug

    @field_validator("description", "phone")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class RestaurantCreate(RestaurantFields):
    owner_id: UUID | None = None


class RestaurantUpdate(RestaurantFields):
    is_active: bool


class RestaurantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    name: str
    slug: str
    description: str | None
    address: str
    phone: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class RestaurantPage(BaseModel):
    items: list[RestaurantResponse]
    page: int
    page_size: int
    total: int


class MenuItemFields(CatalogRequest):
    item_name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(max_length=4000)
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    availability: bool

    @field_validator("item_name")
    @classmethod
    def strip_item_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Item name must not be blank")
        return value

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class MenuItemCreate(MenuItemFields):
    description: str | None = Field(default=None, max_length=4000)
    availability: bool = True


class MenuItemUpdate(MenuItemFields):
    pass


class MenuItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    restaurant_id: UUID
    item_name: str = Field(validation_alias="name")
    description: str | None
    price: Decimal
    availability: bool = Field(validation_alias="is_available")
    created_at: datetime
    updated_at: datetime


class MenuItemPage(BaseModel):
    items: list[MenuItemResponse]
    page: int
    page_size: int
    total: int
