from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_customer_order,
    get_db,
    require_roles,
)
from backend.app.core.rate_limit import rate_limit
from backend.app.models import Order, PaymentLedger, User, UserRole
from backend.app.schemas.payments import (
    DummyPaymentRequest,
    PaymentPage,
    PaymentResponse,
    RefundDecision,
    RefundProcessRequest,
    RefundRequest,
)
from backend.app.services.payment_service import (
    get_order_payment,
    get_payment_for_user,
    get_refund_for_user,
    initiate_dummy_payment,
    list_refunds,
    process_refund,
    request_refund,
)

router = APIRouter()


@router.post(
    "/orders/{order_id}/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["payments"],
)
def post_dummy_payment(
    payload: DummyPaymentRequest,
    _: None = Depends(rate_limit("payments.initiate")),
    order: Order = Depends(get_customer_order),
    customer: User = Depends(require_roles(UserRole.CUSTOMER)),
    db: Session = Depends(get_db),
) -> PaymentLedger:
    return initiate_dummy_payment(order, customer, payload, db)


@router.get(
    "/orders/{order_id}/payment",
    response_model=PaymentResponse,
    tags=["payments"],
)
def get_order_payment_status(
    order: Order = Depends(get_customer_order),
    db: Session = Depends(get_db),
) -> PaymentLedger:
    return get_order_payment(order, db)


@router.get(
    "/payments/{payment_id}",
    response_model=PaymentResponse,
    tags=["payments"],
)
def get_payment_status(
    payment_id: UUID,
    current_user: User = Depends(
        require_roles(UserRole.CUSTOMER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> PaymentLedger:
    return get_payment_for_user(payment_id, current_user, db)


@router.post(
    "/orders/{order_id}/refunds",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["refunds"],
)
def post_refund_request(
    payload: RefundRequest,
    _: None = Depends(rate_limit("refunds.create")),
    order: Order = Depends(get_customer_order),
    customer: User = Depends(require_roles(UserRole.CUSTOMER)),
    db: Session = Depends(get_db),
) -> PaymentLedger:
    return request_refund(order, customer, payload, db)


@router.get(
    "/refunds",
    response_model=PaymentPage,
    tags=["refunds"],
)
def get_refund_requests(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(
        require_roles(UserRole.CUSTOMER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> PaymentPage:
    refunds, total = list_refunds(current_user, db, page, page_size)
    return PaymentPage(
        items=refunds,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get(
    "/refunds/{refund_id}",
    response_model=PaymentResponse,
    tags=["refunds"],
)
def get_refund_request(
    refund_id: UUID,
    current_user: User = Depends(
        require_roles(UserRole.CUSTOMER, UserRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> PaymentLedger:
    return get_refund_for_user(refund_id, current_user, db)


@router.patch(
    "/admin/refunds/{refund_id}",
    response_model=PaymentResponse,
    tags=["refunds"],
)
def patch_refund_request(
    refund_id: UUID,
    payload: RefundProcessRequest,
    _: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> PaymentLedger:
    return process_refund(
        refund_id,
        RefundDecision(payload.status.value),
        db,
    )
