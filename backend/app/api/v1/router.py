from fastapi import APIRouter

from backend.app.api.v1.endpoints import (
    auth,
    catalog,
    health,
    insights,
    orders,
    payments,
    reviews,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, tags=["authentication"])
api_router.include_router(catalog.router)
api_router.include_router(orders.router)
api_router.include_router(insights.router)
api_router.include_router(payments.router)
api_router.include_router(reviews.router)
