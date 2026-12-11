from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_db,
    get_owned_menu_item,
    get_owned_restaurant,
    require_roles,
)
from backend.app.models import MenuItem, Restaurant, User, UserRole
from backend.app.schemas.catalog import (
    MenuItemCreate,
    MenuItemPage,
    MenuItemResponse,
    MenuItemUpdate,
    RestaurantCreate,
    RestaurantPage,
    RestaurantResponse,
    RestaurantUpdate,
)
from backend.app.services.catalog_service import (
    create_menu_item,
    create_restaurant,
    delete_menu_item,
    delete_restaurant,
    get_public_restaurant,
    get_viewable_menu_item,
    list_owned_restaurants,
    list_menu_items,
    list_restaurants,
    update_menu_item,
    update_restaurant,
)

router = APIRouter()


@router.get(
    "/owner/restaurants",
    response_model=RestaurantPage,
    tags=["restaurants"],
)
def get_owned_restaurants(
    current_user: User = Depends(
        require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN)
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> RestaurantPage:
    restaurants, total = list_owned_restaurants(
        current_user,
        db,
        page,
        page_size,
    )
    return RestaurantPage(
        items=restaurants,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post(
    "/restaurants",
    response_model=RestaurantResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["restaurants"],
)
def post_restaurant(
    payload: RestaurantCreate,
    current_user: User = Depends(
        require_roles(UserRole.RESTAURANT_OWNER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> Restaurant:
    return create_restaurant(payload, current_user, db)


@router.get(
    "/restaurants",
    response_model=RestaurantPage,
    tags=["restaurants"],
)
def get_restaurants(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> RestaurantPage:
    restaurants, total = list_restaurants(db, page, page_size)
    return RestaurantPage(items=restaurants, page=page, page_size=page_size, total=total)


@router.get(
    "/restaurants/{restaurant_id}",
    response_model=RestaurantResponse,
    tags=["restaurants"],
)
def get_restaurant(
    restaurant_id: UUID,
    db: Session = Depends(get_db),
) -> Restaurant:
    return get_public_restaurant(restaurant_id, db)


@router.put(
    "/restaurants/{restaurant_id}",
    response_model=RestaurantResponse,
    tags=["restaurants"],
)
def put_restaurant(
    payload: RestaurantUpdate,
    restaurant: Restaurant = Depends(get_owned_restaurant),
    db: Session = Depends(get_db),
) -> Restaurant:
    return update_restaurant(restaurant, payload, db)


@router.delete(
    "/restaurants/{restaurant_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    tags=["restaurants"],
)
def remove_restaurant(
    restaurant: Restaurant = Depends(get_owned_restaurant),
    db: Session = Depends(get_db),
) -> Response:
    delete_restaurant(restaurant, db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/restaurants/{restaurant_id}/menu",
    response_model=MenuItemResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["menu"],
)
def post_menu_item(
    payload: MenuItemCreate,
    restaurant: Restaurant = Depends(get_owned_restaurant),
    db: Session = Depends(get_db),
) -> MenuItem:
    return create_menu_item(restaurant, payload, db)


@router.get(
    "/restaurants/{restaurant_id}/menu",
    response_model=MenuItemPage,
    tags=["menu"],
)
def get_restaurant_menu(
    restaurant_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(
        require_roles(
            UserRole.CUSTOMER,
            UserRole.RESTAURANT_OWNER,
            UserRole.COURIER,
            UserRole.ADMIN,
        )
    ),
    db: Session = Depends(get_db),
) -> MenuItemPage:
    menu_items, total = list_menu_items(
        restaurant_id,
        current_user,
        db,
        page,
        page_size,
    )
    return MenuItemPage(items=menu_items, page=page, page_size=page_size, total=total)


@router.get(
    "/menu/{menu_item_id}",
    response_model=MenuItemResponse,
    tags=["menu"],
)
def get_menu_item(
    menu_item_id: UUID,
    current_user: User = Depends(
        require_roles(
            UserRole.CUSTOMER,
            UserRole.RESTAURANT_OWNER,
            UserRole.COURIER,
            UserRole.ADMIN,
        )
    ),
    db: Session = Depends(get_db),
) -> MenuItem:
    return get_viewable_menu_item(menu_item_id, current_user, db)


@router.put(
    "/menu/{menu_item_id}",
    response_model=MenuItemResponse,
    tags=["menu"],
)
def put_menu_item(
    payload: MenuItemUpdate,
    menu_item: MenuItem = Depends(get_owned_menu_item),
    db: Session = Depends(get_db),
) -> MenuItem:
    return update_menu_item(menu_item, payload, db)


@router.delete(
    "/menu/{menu_item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    tags=["menu"],
)
def remove_menu_item(
    menu_item: MenuItem = Depends(get_owned_menu_item),
    db: Session = Depends(get_db),
) -> Response:
    delete_menu_item(menu_item, db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
