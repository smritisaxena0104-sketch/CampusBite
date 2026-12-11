from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_assigned_order,
    get_customer_order,
    get_db,
    get_delivery_partner,
    get_owned_restaurant,
    get_restaurant_order,
    require_roles,
)
from backend.app.core.rate_limit import rate_limit
from backend.app.models import Order, Restaurant, User, UserRole
from backend.app.schemas.orders import (
    DeliveryPartnerPage,
    OrderCreateRequest,
    OrderPage,
    OrderResponse,
    OrderStatusUpdateRequest,
)
from backend.app.services.order_service import (
    assign_delivery_partner,
    create_order,
    get_order_with_items,
    list_customer_orders,
    list_delivery_partners,
    list_delivery_orders,
    list_restaurant_orders,
    update_delivery_status,
)
from backend.app.tasks.order_tasks import create_owner_order_reminder

router = APIRouter()


@router.get(
    "/delivery/partners",
    response_model=DeliveryPartnerPage,
    tags=["delivery"],
)
def get_active_delivery_partners(
    _: User = Depends(
        require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN)
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
) -> DeliveryPartnerPage:
    partners, total = list_delivery_partners(db, page, page_size)
    return DeliveryPartnerPage(
        items=partners,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post(
    "/orders",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["orders"],
)
def post_order(
    payload: OrderCreateRequest,
    background_tasks: BackgroundTasks,
    _: None = Depends(rate_limit("orders.create")),
    customer: User = Depends(require_roles(UserRole.CUSTOMER)),
    db: Session = Depends(get_db),
) -> Order:
    order = create_order(payload, customer, db)
    background_tasks.add_task(create_owner_order_reminder, order.id)
    return order


@router.get(
    "/orders",
    response_model=OrderPage,
    tags=["orders"],
)
def get_customer_orders(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    customer: User = Depends(require_roles(UserRole.CUSTOMER, UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> OrderPage:
    orders, total = list_customer_orders(customer, db, page, page_size)
    return OrderPage(items=orders, page=page, page_size=page_size, total=total)


@router.get(
    "/orders/{order_id}",
    response_model=OrderResponse,
    tags=["orders"],
)
def get_customer_order_details(
    order: Order = Depends(get_customer_order),
    db: Session = Depends(get_db),
) -> Order:
    return get_order_with_items(order, db)


@router.get(
    "/restaurants/{restaurant_id}/orders",
    response_model=OrderPage,
    tags=["restaurant orders"],
)
def get_restaurant_orders(
    restaurant: Restaurant = Depends(get_owned_restaurant),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> OrderPage:
    orders, total = list_restaurant_orders(
        restaurant.id,
        db,
        page,
        page_size,
    )
    return OrderPage(items=orders, page=page, page_size=page_size, total=total)


@router.get(
    "/restaurants/{restaurant_id}/orders/{order_id}",
    response_model=OrderResponse,
    tags=["restaurant orders"],
)
def get_restaurant_order_details(
    order: Order = Depends(get_restaurant_order),
    db: Session = Depends(get_db),
) -> Order:
    return get_order_with_items(order, db)


@router.put(
    "/restaurants/{restaurant_id}/orders/{order_id}/delivery-partners/{delivery_partner_id}",
    response_model=OrderResponse,
    tags=["restaurant orders"],
)
def put_delivery_partner_assignment(
    order: Order = Depends(get_restaurant_order),
    delivery_partner: User = Depends(get_delivery_partner),
    db: Session = Depends(get_db),
) -> Order:
    return assign_delivery_partner(order, delivery_partner, db)


@router.get(
    "/delivery/orders",
    response_model=OrderPage,
    tags=["delivery"],
)
def get_delivery_orders(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    delivery_partner: User = Depends(require_roles(UserRole.COURIER, UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> OrderPage:
    orders, total = list_delivery_orders(delivery_partner, db, page, page_size)
    return OrderPage(items=orders, page=page, page_size=page_size, total=total)


@router.get(
    "/delivery/orders/{order_id}",
    response_model=OrderResponse,
    tags=["delivery"],
)
def get_assigned_order_details(
    order: Order = Depends(get_assigned_order),
    db: Session = Depends(get_db),
) -> Order:
    return get_order_with_items(order, db)


@router.patch(
    "/delivery/orders/{order_id}/status",
    response_model=OrderResponse,
    tags=["delivery"],
)
def patch_delivery_order_status(
    payload: OrderStatusUpdateRequest,
    order: Order = Depends(get_assigned_order),
    delivery_partner: User = Depends(
        require_roles(UserRole.COURIER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> Order:
    return update_delivery_status(
        order,
        delivery_partner,
        payload.status,
        db,
    )
