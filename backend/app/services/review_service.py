from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.errors import AppError
from backend.app.models import Order, OrderStatus, Restaurant, Review, User, UserRole
from backend.app.schemas.reviews import ReviewCreateRequest


def _not_found(resource: str) -> AppError:
    return AppError(404, "RESOURCE_NOT_FOUND", f"{resource} not found.")


def _lock_order(order_id: UUID, db: Session) -> Order:
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise _not_found("Order")
    return order


def create_review(
    order: Order,
    customer: User,
    payload: ReviewCreateRequest,
    db: Session,
) -> Review:
    locked_order = _lock_order(order.id, db)
    if locked_order.customer_id != customer.id:
        raise _not_found("Order")
    if locked_order.status not in (OrderStatus.DELIVERED, OrderStatus.COMPLETED):
        raise AppError(409, "ORDER_NOT_REVIEWABLE", "Only completed orders can be reviewed.")
    if db.scalar(select(Review.id).where(Review.order_id == locked_order.id)) is not None:
        raise AppError(409, "REVIEW_ALREADY_EXISTS", "This order already has a review.")

    review = Review(
        order_id=locked_order.id,
        rating=payload.rating,
        comment=payload.comment,
    )
    db.add(review)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "REVIEW_ALREADY_EXISTS", "This order already has a review.") from exc
    db.refresh(review)
    return review


def list_customer_reviews(
    customer: User,
    db: Session,
    page: int,
    page_size: int,
) -> tuple[list[Review], int]:
    statement = select(Review).join(Order, Review.order_id == Order.id)
    count_statement = select(func.count()).select_from(Review).join(
        Order, Review.order_id == Order.id
    )
    if customer.role != UserRole.ADMIN:
        statement = statement.where(Order.customer_id == customer.id)
        count_statement = count_statement.where(Order.customer_id == customer.id)

    total = db.scalar(count_statement) or 0
    reviews = list(
        db.scalars(
            statement
            .order_by(Review.created_at.desc(), Review.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return reviews, total


def get_review_for_customer(
    review_id: UUID,
    customer: User,
    db: Session,
) -> Review:
    statement = (
        select(Review)
        .join(Order, Review.order_id == Order.id)
        .where(Review.id == review_id)
    )
    if customer.role != UserRole.ADMIN:
        statement = statement.where(Order.customer_id == customer.id)
    review = db.scalar(statement)
    if review is None:
        raise _not_found("Review")
    return review


def list_restaurant_reviews(
    restaurant_id: UUID,
    db: Session,
    page: int,
    page_size: int,
) -> tuple[list[Review], int]:
    restaurant = db.scalar(
        select(Restaurant).where(
            Restaurant.id == restaurant_id,
            Restaurant.is_active.is_(True),
        )
    )
    if restaurant is None:
        raise _not_found("Restaurant")

    filters = (Order.restaurant_id == restaurant_id,)
    total = db.scalar(
        select(func.count())
        .select_from(Review)
        .join(Order, Review.order_id == Order.id)
        .where(*filters)
    ) or 0
    reviews = list(
        db.scalars(
            select(Review)
            .join(Order, Review.order_id == Order.id)
            .where(*filters)
            .order_by(Review.created_at.desc(), Review.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return reviews, total


def delete_review(review_id: UUID, db: Session) -> None:
    review = db.get(Review, review_id)
    if review is None:
        raise _not_found("Review")
    db.delete(review)
    db.commit()
