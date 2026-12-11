from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_customer_order,
    get_db,
    require_roles,
)
from backend.app.core.rate_limit import rate_limit
from backend.app.models import Order, Review, User, UserRole
from backend.app.schemas.reviews import (
    ReviewCreateRequest,
    ReviewPage,
    ReviewResponse,
)
from backend.app.services.review_service import (
    create_review,
    delete_review,
    get_review_for_customer,
    list_customer_reviews,
    list_restaurant_reviews,
)

router = APIRouter()


@router.post(
    "/orders/{order_id}/reviews",
    response_model=ReviewResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["reviews"],
)
def post_order_review(
    payload: ReviewCreateRequest,
    _: None = Depends(rate_limit("reviews.create")),
    order: Order = Depends(get_customer_order),
    customer: User = Depends(require_roles(UserRole.CUSTOMER)),
    db: Session = Depends(get_db),
) -> Review:
    return create_review(order, customer, payload, db)


@router.get(
    "/reviews",
    response_model=ReviewPage,
    tags=["reviews"],
)
def get_customer_reviews(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    customer: User = Depends(
        require_roles(UserRole.CUSTOMER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> ReviewPage:
    reviews, total = list_customer_reviews(customer, db, page, page_size)
    return ReviewPage(
        items=reviews,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get(
    "/reviews/{review_id}",
    response_model=ReviewResponse,
    tags=["reviews"],
)
def get_customer_review(
    review_id: UUID,
    customer: User = Depends(
        require_roles(UserRole.CUSTOMER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> Review:
    return get_review_for_customer(review_id, customer, db)


@router.get(
    "/restaurants/{restaurant_id}/reviews",
    response_model=ReviewPage,
    tags=["reviews"],
)
def get_public_restaurant_reviews(
    restaurant_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> ReviewPage:
    reviews, total = list_restaurant_reviews(
        restaurant_id,
        db,
        page,
        page_size,
    )
    return ReviewPage(
        items=reviews,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.delete(
    "/admin/reviews/{review_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    tags=["reviews"],
)
def delete_review_as_admin(
    review_id: UUID,
    _: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> Response:
    delete_review(review_id, db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
