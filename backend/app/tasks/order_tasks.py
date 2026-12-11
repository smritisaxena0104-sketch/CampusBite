import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.app.db.session import SessionLocal
from backend.app.models import AdminReminder, Order, OrderStatus, Restaurant

logger = logging.getLogger(__name__)


def create_owner_order_reminder(order_id: UUID) -> None:
    try:
        with SessionLocal() as db:
            order = db.scalar(
                select(Order).where(
                    Order.id == order_id,
                    Order.status.in_((OrderStatus.NEW, OrderStatus.PENDING)),
                )
            )
            if order is None:
                return

            existing_reminder = db.scalar(
                select(AdminReminder.id).where(
                    AdminReminder.order_id == order.id,
                )
            )
            if existing_reminder is not None:
                return

            restaurant = db.get(Restaurant, order.restaurant_id)
            if restaurant is None:
                return

            db.add(
                AdminReminder(
                    created_by_user_id=order.customer_id,
                    recipient_user_id=restaurant.owner_id,
                    restaurant_id=restaurant.id,
                    order_id=order.id,
                    title="New order needs review",
                    message="A new order is ready for review in your owner dashboard.",
                )
            )
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                if db.scalar(
                    select(AdminReminder.id).where(
                        AdminReminder.order_id == order.id,
                    )
                ) is None:
                    raise
                return
            logger.info("Owner reminder queued for a new order")
    except Exception as exc:
        logger.error(
            "Owner reminder task failed; error_type=%s",
            type(exc).__name__,
        )
