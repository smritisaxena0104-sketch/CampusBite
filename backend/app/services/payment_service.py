import logging
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.errors import AppError
from backend.app.models import (
    Order,
    OrderStatus,
    PaymentEntryStatus,
    PaymentEntryType,
    PaymentLedger,
    User,
    UserRole,
)
from backend.app.schemas.payments import (
    DummyPaymentOutcome,
    DummyPaymentRequest,
    RefundDecision,
    RefundRequest,
)

logger = logging.getLogger(__name__)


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


def _commit_or_raise_conflict(db: Session, code: str, message: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, code, message) from exc


def initiate_dummy_payment(
    order: Order,
    customer: User,
    payload: DummyPaymentRequest,
    db: Session,
) -> PaymentLedger:
    locked_order = _lock_order(order.id, db)
    if locked_order.customer_id != customer.id:
        raise _not_found("Order")
    if locked_order.status in (OrderStatus.REJECTED, OrderStatus.CANCELLED):
        raise AppError(409, "ORDER_NOT_PAYABLE", "Rejected or cancelled orders cannot be paid.")
    if locked_order.total <= Decimal("0.00"):
        raise AppError(409, "ORDER_HAS_NO_CHARGE", "Zero-value orders do not need a payment.")

    existing_charge = db.scalar(
        select(PaymentLedger.id).where(
            PaymentLedger.order_id == locked_order.id,
            PaymentLedger.entry_type == PaymentEntryType.CHARGE,
        )
    )
    if existing_charge is not None:
        raise AppError(409, "PAYMENT_ALREADY_INITIATED", "A payment has already been initiated for this order.")

    entry = PaymentLedger(
        order_id=locked_order.id,
        actor_user_id=customer.id,
        entry_type=PaymentEntryType.CHARGE,
        status=PaymentEntryStatus(payload.outcome.value),
        amount=locked_order.total,
        currency=locked_order.currency,
        provider_reference=f"dummy-{uuid4().hex}",
    )
    db.add(entry)
    _commit_or_raise_conflict(
        db,
        "PAYMENT_ALREADY_INITIATED",
        "A payment has already been initiated for this order.",
    )
    db.refresh(entry)
    logger.info("Dummy payment recorded: outcome=%s", entry.status.value)
    return entry


def get_order_payment(order: Order, db: Session) -> PaymentLedger:
    payment = db.scalar(
        select(PaymentLedger).where(
            PaymentLedger.order_id == order.id,
            PaymentLedger.entry_type == PaymentEntryType.CHARGE,
        )
    )
    if payment is None:
        raise _not_found("Payment")
    return payment


def get_payment_for_user(
    payment_id: UUID,
    current_user: User,
    db: Session,
) -> PaymentLedger:
    statement = (
        select(PaymentLedger)
        .join(Order, PaymentLedger.order_id == Order.id)
        .where(PaymentLedger.id == payment_id)
    )
    if current_user.role != UserRole.ADMIN:
        statement = statement.where(Order.customer_id == current_user.id)
    payment = db.scalar(statement)
    if payment is None:
        raise _not_found("Payment")
    return payment


def request_refund(
    order: Order,
    customer: User,
    payload: RefundRequest,
    db: Session,
) -> PaymentLedger:
    locked_order = _lock_order(order.id, db)
    if locked_order.customer_id != customer.id:
        raise _not_found("Order")
    if locked_order.status not in (OrderStatus.DELIVERED, OrderStatus.COMPLETED):
        raise AppError(409, "ORDER_NOT_REFUNDABLE", "Only delivered orders are eligible for refunds.")

    charge = db.scalar(
        select(PaymentLedger)
        .where(
            PaymentLedger.order_id == locked_order.id,
            PaymentLedger.entry_type == PaymentEntryType.CHARGE,
            PaymentLedger.status == PaymentEntryStatus.SUCCEEDED,
        )
        .with_for_update()
    )
    if charge is None:
        raise AppError(409, "SUCCESSFUL_PAYMENT_REQUIRED", "A successful payment is required for a refund.")

    pending_refund = db.scalar(
        select(PaymentLedger.id).where(
            PaymentLedger.order_id == locked_order.id,
            PaymentLedger.entry_type == PaymentEntryType.REFUND,
            PaymentLedger.status == PaymentEntryStatus.PENDING,
        )
    )
    if pending_refund is not None:
        raise AppError(409, "REFUND_ALREADY_PENDING", "A refund request is already pending for this order.")

    reserved_amount = db.scalar(
        select(func.coalesce(func.sum(PaymentLedger.amount), 0)).where(
            PaymentLedger.order_id == locked_order.id,
            PaymentLedger.entry_type == PaymentEntryType.REFUND,
            PaymentLedger.status.in_(
                (PaymentEntryStatus.PENDING, PaymentEntryStatus.SUCCEEDED)
            ),
        )
    ) or Decimal("0.00")
    if payload.amount > charge.amount - reserved_amount:
        raise AppError(
            409,
            "REFUND_EXCEEDS_PAYMENT",
            "The requested refund exceeds the remaining paid amount.",
        )

    refund = PaymentLedger(
        order_id=locked_order.id,
        actor_user_id=customer.id,
        entry_type=PaymentEntryType.REFUND,
        status=PaymentEntryStatus.PENDING,
        amount=payload.amount,
        currency=charge.currency,
        reason=payload.reason,
    )
    db.add(refund)
    _commit_or_raise_conflict(
        db,
        "REFUND_ALREADY_PENDING",
        "A refund request is already pending or conflicts with the paid amount.",
    )
    db.refresh(refund)
    logger.info("Refund request created")
    return refund


def list_refunds(
    current_user: User,
    db: Session,
    page: int,
    page_size: int,
) -> tuple[list[PaymentLedger], int]:
    statement = select(PaymentLedger).where(
        PaymentLedger.entry_type == PaymentEntryType.REFUND
    )
    count_statement = select(func.count()).select_from(PaymentLedger).where(
        PaymentLedger.entry_type == PaymentEntryType.REFUND
    )
    if current_user.role != UserRole.ADMIN:
        statement = statement.join(Order, PaymentLedger.order_id == Order.id).where(
            Order.customer_id == current_user.id
        )
        count_statement = count_statement.join(
            Order, PaymentLedger.order_id == Order.id
        ).where(Order.customer_id == current_user.id)

    total = db.scalar(count_statement) or 0
    refunds = list(
        db.scalars(
            statement
            .order_by(PaymentLedger.created_at.desc(), PaymentLedger.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return refunds, total


def get_refund_for_user(
    refund_id: UUID,
    current_user: User,
    db: Session,
) -> PaymentLedger:
    statement = (
        select(PaymentLedger)
        .join(Order, PaymentLedger.order_id == Order.id)
        .where(
            PaymentLedger.id == refund_id,
            PaymentLedger.entry_type == PaymentEntryType.REFUND,
        )
    )
    if current_user.role != UserRole.ADMIN:
        statement = statement.where(Order.customer_id == current_user.id)
    refund = db.scalar(statement)
    if refund is None:
        raise _not_found("Refund")
    return refund


def process_refund(
    refund_id: UUID,
    decision: RefundDecision,
    db: Session,
) -> PaymentLedger:
    refund = db.scalar(
        select(PaymentLedger)
        .where(
            PaymentLedger.id == refund_id,
            PaymentLedger.entry_type == PaymentEntryType.REFUND,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if refund is None:
        raise _not_found("Refund")
    if refund.status != PaymentEntryStatus.PENDING:
        raise AppError(409, "REFUND_ALREADY_PROCESSED", "Only pending refunds can be processed.")

    order = _lock_order(refund.order_id, db)
    if decision == RefundDecision.SUCCEEDED:
        charge = db.scalar(
            select(PaymentLedger)
            .where(
                PaymentLedger.order_id == order.id,
                PaymentLedger.entry_type == PaymentEntryType.CHARGE,
                PaymentLedger.status == PaymentEntryStatus.SUCCEEDED,
            )
            .with_for_update()
        )
        if charge is None:
            raise AppError(409, "SUCCESSFUL_PAYMENT_REQUIRED", "A successful payment is required for a refund.")
        completed_refunds = db.scalar(
            select(func.coalesce(func.sum(PaymentLedger.amount), 0)).where(
                PaymentLedger.order_id == order.id,
                PaymentLedger.entry_type == PaymentEntryType.REFUND,
                PaymentLedger.status == PaymentEntryStatus.SUCCEEDED,
            )
        ) or Decimal("0.00")
        if completed_refunds + refund.amount > charge.amount:
            raise AppError(
                409,
                "REFUND_EXCEEDS_PAYMENT",
                "Processed refunds cannot exceed the successful payment amount.",
            )
        refund.status = PaymentEntryStatus.SUCCEEDED
    else:
        refund.status = PaymentEntryStatus.FAILED

    _commit_or_raise_conflict(
        db,
        "REFUND_PROCESSING_CONFLICT",
        "The refund could not be processed because its state changed.",
    )
    db.refresh(refund)
    logger.info("Refund processed: outcome=%s", refund.status.value)
    return refund
