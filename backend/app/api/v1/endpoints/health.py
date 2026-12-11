import logging

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.core.errors import AppError

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
def readiness_check(db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.error(
            "Database readiness probe failed; error_type=%s",
            type(exc).__name__,
        )
        raise AppError(
            status_code=503,
            code="DATABASE_UNAVAILABLE",
            message="The database is currently unavailable.",
        ) from exc
    return {"status": "ok", "database": "ok"}
