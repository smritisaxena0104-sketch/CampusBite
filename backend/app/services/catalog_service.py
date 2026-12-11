from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.errors import AppError
from backend.app.models import MenuItem, Order, Restaurant, User, UserRole
from backend.app.schemas.catalog import (
    MenuItemCreate,
    MenuItemUpdate,
    RestaurantCreate,
    RestaurantUpdate,
)


def _commit_or_raise_conflict(db: Session, code: str, message: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, code, message) from exc


def _not_found(resource: str) -> AppError:
    return AppError(404, "RESOURCE_NOT_FOUND", f"{resource} not found.")


def create_restaurant(
    payload: RestaurantCreate,
    current_user: User,
    db: Session,
) -> Restaurant:
    if current_user.role == UserRole.RESTAURANT_OWNER:
        if payload.owner_id is not None and payload.owner_id != current_user.id:
            raise AppError(403, "FORBIDDEN", "Owners can only create restaurants for themselves.")
        owner_id = current_user.id
    else:
        if payload.owner_id is None:
            raise AppError(422, "OWNER_REQUIRED", "An owner_id is required for administrator-created restaurants.")
        owner = db.get(User, payload.owner_id)
        if (
            owner is None
            or owner.role != UserRole.RESTAURANT_OWNER
            or not owner.is_active
        ):
            raise AppError(422, "INVALID_RESTAURANT_OWNER", "owner_id must identify an active restaurant owner.")
        owner_id = owner.id

    restaurant = Restaurant(
        owner_id=owner_id,
        name=payload.name,
        slug=payload.slug,
        description=payload.description,
        address=payload.address,
        phone=payload.phone,
    )
    db.add(restaurant)
    _commit_or_raise_conflict(
        db,
        "RESTAURANT_CONFLICT",
        "The restaurant conflicts with an existing slug or owner record.",
    )
    db.refresh(restaurant)
    return restaurant


def list_restaurants(db: Session, page: int, page_size: int) -> tuple[list[Restaurant], int]:
    filters = (Restaurant.is_active.is_(True),)
    total = db.scalar(select(func.count()).select_from(Restaurant).where(*filters)) or 0
    restaurants = list(
        db.scalars(
            select(Restaurant)
            .where(*filters)
            .order_by(Restaurant.name, Restaurant.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return restaurants, total


def list_owned_restaurants(
    current_user: User,
    db: Session,
    page: int,
    page_size: int,
) -> tuple[list[Restaurant], int]:
    filters = (
        []
        if current_user.role == UserRole.ADMIN
        else [Restaurant.owner_id == current_user.id]
    )
    total = db.scalar(
        select(func.count()).select_from(Restaurant).where(*filters)
    ) or 0
    restaurants = list(
        db.scalars(
            select(Restaurant)
            .where(*filters)
            .order_by(Restaurant.name, Restaurant.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return restaurants, total


def get_public_restaurant(restaurant_id: UUID, db: Session) -> Restaurant:
    restaurant = db.scalar(
        select(Restaurant).where(
            Restaurant.id == restaurant_id,
            Restaurant.is_active.is_(True),
        )
    )
    if restaurant is None:
        raise _not_found("Restaurant")
    return restaurant


def update_restaurant(
    restaurant: Restaurant,
    payload: RestaurantUpdate,
    db: Session,
) -> Restaurant:
    restaurant.name = payload.name
    restaurant.slug = payload.slug
    restaurant.description = payload.description
    restaurant.address = payload.address
    restaurant.phone = payload.phone
    restaurant.is_active = payload.is_active
    _commit_or_raise_conflict(
        db,
        "RESTAURANT_CONFLICT",
        "A restaurant with this slug already exists.",
    )
    db.refresh(restaurant)
    return restaurant


def delete_restaurant(restaurant: Restaurant, db: Session) -> None:
    has_menu_items = db.scalar(
        select(MenuItem.id).where(MenuItem.restaurant_id == restaurant.id).limit(1)
    )
    has_orders = db.scalar(
        select(Order.id).where(Order.restaurant_id == restaurant.id).limit(1)
    )
    if has_menu_items is not None or has_orders is not None:
        raise AppError(
            409,
            "RESTAURANT_IN_USE",
            "A restaurant with menu items or orders cannot be deleted.",
        )

    db.delete(restaurant)
    _commit_or_raise_conflict(
        db,
        "RESTAURANT_IN_USE",
        "A restaurant with menu items or orders cannot be deleted.",
    )


def create_menu_item(
    restaurant: Restaurant,
    payload: MenuItemCreate,
    db: Session,
) -> MenuItem:
    menu_item = MenuItem(
        restaurant_id=restaurant.id,
        name=payload.item_name,
        description=payload.description,
        price=payload.price,
        is_available=payload.availability,
    )
    db.add(menu_item)
    _commit_or_raise_conflict(
        db,
        "MENU_ITEM_CONFLICT",
        "The restaurant or menu item could not be saved because of a conflicting record.",
    )
    db.refresh(menu_item)
    return menu_item


def list_menu_items(
    restaurant_id: UUID,
    current_user: User,
    db: Session,
    page: int,
    page_size: int,
) -> tuple[list[MenuItem], int]:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise _not_found("Restaurant")

    filters = [MenuItem.restaurant_id == restaurant_id]
    if current_user.role == UserRole.RESTAURANT_OWNER:
        if restaurant.owner_id != current_user.id:
            raise _not_found("Restaurant")
    elif current_user.role != UserRole.ADMIN:
        if not restaurant.is_active:
            raise _not_found("Restaurant")
        filters.append(MenuItem.is_available.is_(True))

    total = db.scalar(select(func.count()).select_from(MenuItem).where(*filters)) or 0
    menu_items = list(
        db.scalars(
            select(MenuItem)
            .where(*filters)
            .order_by(MenuItem.name, MenuItem.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return menu_items, total


def get_viewable_menu_item(
    menu_item_id: UUID,
    current_user: User,
    db: Session,
) -> MenuItem:
    statement = (
        select(MenuItem)
        .join(Restaurant, MenuItem.restaurant_id == Restaurant.id)
        .where(MenuItem.id == menu_item_id)
    )
    if current_user.role == UserRole.RESTAURANT_OWNER:
        statement = statement.where(Restaurant.owner_id == current_user.id)
    elif current_user.role != UserRole.ADMIN:
        statement = statement.where(
            Restaurant.is_active.is_(True),
            MenuItem.is_available.is_(True),
        )

    menu_item = db.scalar(statement)
    if menu_item is None:
        raise _not_found("Menu item")
    return menu_item


def update_menu_item(
    menu_item: MenuItem,
    payload: MenuItemUpdate,
    db: Session,
) -> MenuItem:
    menu_item.name = payload.item_name
    menu_item.description = payload.description
    menu_item.price = payload.price
    menu_item.is_available = payload.availability
    _commit_or_raise_conflict(
        db,
        "MENU_ITEM_CONFLICT",
        "The menu item could not be saved because of a conflicting record.",
    )
    db.refresh(menu_item)
    return menu_item


def delete_menu_item(menu_item: MenuItem, db: Session) -> None:
    db.delete(menu_item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "MENU_ITEM_IN_USE", "This menu item cannot be deleted.") from exc
