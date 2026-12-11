from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db, require_roles
from backend.app.core.rate_limit import rate_limit
from backend.app.models import User, UserRole
from backend.app.schemas.insights import OrderInsightsResponse
from backend.app.services.insights_service import generate_customer_order_insights

router = APIRouter()


@router.get(
    "/insights/orders",
    response_model=OrderInsightsResponse,
    tags=["insights"],
)
def get_order_insights(
    _: None = Depends(rate_limit("insights.orders")),
    customer: User = Depends(require_roles(UserRole.CUSTOMER)),
    db: Session = Depends(get_db),
) -> OrderInsightsResponse:
    return generate_customer_order_insights(customer, db)
