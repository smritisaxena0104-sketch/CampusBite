import logging
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from backend.app.core.errors import AppError
from backend.app.models import (
    FulfillmentType,
    MenuItem,
    Order,
    OrderItem,
    OrderStatus,
    Restaurant,
    User,
    UserRole,
)
from backend.app.schemas.orders import OrderCreateRequest

logger = logging.getLogger(__name__)


def _not_found(resource: str) -> AppError:
    return AppError(404, "RESOURCE_NOT_FOUND", f"{resource} not found.")


def _commit_or_raise_conflict(db: Session, code: str, message: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, code, message) from exc


def _get_locked_order(order_id: UUID, db: Session) -> Order:
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise _not_found("Order")
    return order


def get_order_with_items(order: Order, db: Session) -> Order:
    return db.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order.id)
        .execution_options(populate_existing=True)
    ) or order


def create_order(
    payload: OrderCreateRequest,
    customer: User,
    db: Session,
) -> Order:
    item_ids = [item.menu_item_id for item in payload.items]
    menu_items = list(
        db.scalars(
            select(MenuItem)
            .where(MenuItem.id.in_(item_ids))
            .with_for_update()
        ).all()
    )
    if len(menu_items) != len(item_ids):
        raise _not_found("One or more menu items")

    restaurant_ids = {item.restaurant_id for item in menu_items}
    if len(restaurant_ids) != 1:
        raise AppError(
            422,
            "MIXED_RESTAURANT_ORDER",
            "All items in an order must belong to the same restaurant.",
        )

    restaurant_id = next(iter(restaurant_ids))
    restaurant = db.scalar(
        select(Restaurant)
        .where(Restaurant.id == restaurant_id)
        .with_for_update()
    )
    if restaurant is None or not restaurant.is_active:
        raise AppError(409, "RESTAURANT_UNAVAILABLE", "The restaurant is not accepting orders.")
    if any(not item.is_available for item in menu_items):
        raise AppError(409, "MENU_ITEM_UNAVAILABLE", "One or more menu items are unavailable.")

    menu_items_by_id = {item.id: item for item in menu_items}
    order_items: list[OrderItem] = []
    subtotal = Decimal("0.00")
    for requested_item in payload.items:
        menu_item = menu_items_by_id[requested_item.menu_item_id]
        line_total = menu_item.price * requested_item.quantity
        subtotal += line_total
        order_items.append(
            OrderItem(
                menu_item_id=menu_item.id,
                item_name=menu_item.name,
                quantity=requested_item.quantity,
                unit_price=menu_item.price,
                line_total=line_total,
            )
        )

    delivery_fee = Decimal("0.00")
    order = Order(
        customer_id=customer.id,
        restaurant_id=restaurant_id,
        status=OrderStatus.NEW,
        fulfillment_type=payload.fulfillment_type,
        delivery_address=payload.delivery_address,
        special_instructions=payload.special_instructions,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total=subtotal + delivery_fee,
        items=order_items,
    )
    db.add(order)
    _commit_or_raise_conflict(
        db,
        "ORDER_CREATE_CONFLICT",
        "The order could not be created because the menu or restaurant changed.",
    )
    db.refresh(order)
    created_order = get_order_with_items(order, db)
    logger.info("Order created")
    return created_order


def list_customer_orders(
    customer: User,
    db: Session,
    page: int,
    page_size: int,
) -> tuple[list[Order], int]:
    filters = [] if customer.role == UserRole.ADMIN else [Order.customer_id == customer.id]
    return _list_orders(db, filters, page, page_size)


def list_restaurant_orders(
    restaurant_id: UUID,
    db: Session,
    page: int,
    page_size: int,
) -> tuple[list[Order], int]:
    return _list_orders(
        db,
        [Order.restaurant_id == restaurant_id],
        page,
        page_size,
    )


def list_delivery_orders(
    delivery_partner: User,
    db: Session,
    page: int,
    page_size: int,
) -> tuple[list[Order], int]:
    filters = (
        []
        if delivery_partner.role == UserRole.ADMIN
        else [Order.courier_id == delivery_partner.id]
    )
    return _list_orders(db, filters, page, page_size)


def list_delivery_partners(
    db: Session,
    page: int,
    page_size: int,
) -> tuple[list[User], int]:
    filters = (
        User.role == UserRole.COURIER,
        User.is_active.is_(True),
    )
    total = db.scalar(
        select(func.count()).select_from(User).where(*filters)
    ) or 0
    partners = list(
        db.scalars(
            select(User)
            .where(*filters)
            .order_by(User.full_name, User.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return partners, total


def _list_orders(
    db: Session,
    filters: list[ColumnElement[bool]],
    page: int,
    page_size: int,
) -> tuple[list[Order], int]:
    total = db.scalar(
        select(func.count()).select_from(Order).where(*filters)
    ) or 0
    orders = list(
        db.scalars(
            select(Order)
            .options(selectinload(Order.items))
            .where(*filters)
            .order_by(Order.placed_at.desc(), Order.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return orders, total


def assign_delivery_partner(
    order: Order,
    delivery_partner: User,
    db: Session,
) -> Order:
    locked_order = _get_locked_order(order.id, db)
    if locked_order.fulfillment_type != FulfillmentType.DELIVERY:
        raise AppError(409, "ORDER_NOT_FOR_DELIVERY", "Only delivery orders can be assigned.")
    if locked_order.status != OrderStatus.NEW or locked_order.courier_id is not None:
        raise AppError(409, "ORDER_NOT_ASSIGNABLE", "Only new, unassigned orders can be assigned.")

    active_partner = db.scalar(
        select(User)
        .where(
            User.id == delivery_partner.id,
            User.role == UserRole.COURIER,
            User.is_active.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if active_partner is None:
        raise _not_found("Active delivery partner")

    locked_order.courier_id = active_partner.id
    locked_order.status = OrderStatus.ASSIGNED
    _commit_or_raise_conflict(
        db,
        "DELIVERY_ASSIGNMENT_CONFLICT",
        "The order could not be assigned because its current state changed.",
    )
    db.refresh(locked_order)
    return get_order_with_items(locked_order, db)


def update_delivery_status(
    order: Order,
    delivery_partner: User,
    next_status: OrderStatus,
    db: Session,
) -> Order:
    locked_order = _get_locked_order(order.id, db)
    if (
        delivery_partner.role != UserRole.ADMIN
        and locked_order.courier_id != delivery_partner.id
    ):
        raise _not_found("Order")
    if locked_order.fulfillment_type != FulfillmentType.DELIVERY:
        raise AppError(409, "ORDER_NOT_FOR_DELIVERY", "Only delivery orders have delivery status transitions.")

    allowed_next_status = {
        OrderStatus.ASSIGNED: OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.OUT_FOR_DELIVERY: OrderStatus.DELIVERED,
    }.get(locked_order.status)
    if next_status != allowed_next_status:
        raise AppError(
            409,
            "INVALID_ORDER_TRANSITION",
            "Order status must advance through Assigned, OutForDelivery, and Delivered in order.",
        )

    previous_status = locked_order.status
    locked_order.status = next_status
    _commit_or_raise_conflict(
        db,
        "ORDER_STATUS_CONFLICT",
        "The order status could not be changed because its current state changed.",
    )
    db.refresh(locked_order)
    logger.info(
        "Delivery status changed from=%s to=%s",
        previous_status.value,
        locked_order.status.value,
    )
    return get_order_with_items(locked_order, db)
