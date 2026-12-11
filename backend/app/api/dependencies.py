from collections.abc import Generator
from typing import Callable
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.errors import AppError
from backend.app.core.security import decode_access_token
from backend.app.db.session import SessionLocal
from backend.app.models import (
    FulfillmentType,
    MenuItem,
    Order,
    Restaurant,
    User,
    UserRole,
)

bearer_scheme = HTTPBearer(auto_error=False)


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = AppError(
        status_code=401,
        code="UNAUTHORIZED",
        message="Valid authentication credentials are required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized

    try:
        claims = decode_access_token(credentials.credentials)
        user_id = UUID(claims["sub"])
    except (ValueError, TypeError, KeyError) as exc:
        raise unauthorized from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_roles(*allowed_roles: UserRole) -> Callable[..., User]:
    if not allowed_roles:
        raise ValueError("At least one role must be specified")

    def role_dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise AppError(
                status_code=403,
                code="FORBIDDEN",
                message="You do not have permission to perform this action.",
            )
        return current_user

    role_dependency.__name__ = "require_" + "_or_".join(
        role.value for role in allowed_roles
    )
    return role_dependency


def _resource_not_found(resource: str) -> AppError:
    return AppError(404, "RESOURCE_NOT_FOUND", f"{resource} not found.")


def get_owned_restaurant(
    restaurant_id: UUID,
    current_user: User = Depends(
        require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> Restaurant:
    statement = select(Restaurant).where(Restaurant.id == restaurant_id)
    if current_user.role != UserRole.ADMIN:
        statement = statement.where(Restaurant.owner_id == current_user.id)

    restaurant = db.scalar(statement)
    if restaurant is None:
        raise _resource_not_found("Restaurant")
    return restaurant


def get_owned_menu_item(
    menu_item_id: UUID,
    current_user: User = Depends(
        require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> MenuItem:
    statement = (
        select(MenuItem)
        .join(Restaurant, MenuItem.restaurant_id == Restaurant.id)
        .where(MenuItem.id == menu_item_id)
    )
    if current_user.role != UserRole.ADMIN:
        statement = statement.where(Restaurant.owner_id == current_user.id)

    menu_item = db.scalar(statement)
    if menu_item is None:
        raise _resource_not_found("Menu item")
    return menu_item


def get_customer_order(
    order_id: UUID,
    current_user: User = Depends(
        require_roles(UserRole.CUSTOMER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> Order:
    statement = select(Order).where(Order.id == order_id)
    if current_user.role != UserRole.ADMIN:
        statement = statement.where(Order.customer_id == current_user.id)

    order = db.scalar(statement)
    if order is None:
        raise _resource_not_found("Order")
    return order


def get_restaurant_order(
    restaurant_id: UUID,
    order_id: UUID,
    current_user: User = Depends(
        require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> Order:
    statement = (
        select(Order)
        .join(Restaurant, Order.restaurant_id == Restaurant.id)
        .where(Order.id == order_id, Restaurant.id == restaurant_id)
    )
    if current_user.role != UserRole.ADMIN:
        statement = statement.where(Restaurant.owner_id == current_user.id)

    order = db.scalar(statement)
    if order is None:
        raise _resource_not_found("Order")
    return order


def get_assigned_order(
    order_id: UUID,
    current_user: User = Depends(
        require_roles(UserRole.COURIER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> Order:
    statement = select(Order).where(Order.id == order_id)
    if current_user.role != UserRole.ADMIN:
        statement = statement.where(Order.courier_id == current_user.id)

    order = db.scalar(statement)
    if order is None:
        raise _resource_not_found("Order")
    return order


def get_delivery_partner(
    delivery_partner_id: UUID,
    order: Order = Depends(get_restaurant_order),
    db: Session = Depends(get_db),
) -> User:
    if order.fulfillment_type != FulfillmentType.DELIVERY:
        raise AppError(
            409,
            "ORDER_NOT_FOR_DELIVERY",
            "A delivery partner can only be assigned to delivery orders.",
        )

    delivery_partner = db.scalar(
        select(User).where(
            User.id == delivery_partner_id,
            User.role == UserRole.COURIER,
            User.is_active.is_(True),
        )
    )
    if delivery_partner is None:
        raise _resource_not_found("Active delivery partner")
    return delivery_partner
