import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.errors import AppError
from backend.app.core.security import (
    create_access_token,
    hash_password,
    password_hash,
    verify_password,
)
from backend.app.models import User, UserRole
from backend.app.schemas.auth import UserLoginRequest, UserRegistrationRequest

logger = logging.getLogger(__name__)
_DUMMY_PASSWORD_HASH = password_hash.hash("campusbite-dummy-password")


def _invalid_credentials() -> AppError:
    return AppError(
        status_code=401,
        code="INVALID_CREDENTIALS",
        message="Email or password is incorrect.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def register_user(payload: UserRegistrationRequest, db: Session) -> User:
    email = str(payload.email).casefold()
    existing_user = db.scalar(select(User.id).where(User.email == email))
    if existing_user is not None:
        raise AppError(409, "EMAIL_ALREADY_REGISTERED", "An account with this email already exists.")

    user = User(
        full_name=payload.full_name,
        email=email,
        password_hash=hash_password(payload.password.get_secret_value()),
        role=UserRole.CUSTOMER,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            409,
            "EMAIL_ALREADY_REGISTERED",
            "An account with this email already exists.",
        ) from exc
    db.refresh(user)
    return user


def authenticate_user(payload: UserLoginRequest, db: Session) -> tuple[User, str]:
    email = str(payload.email).casefold()
    user = db.scalar(select(User).where(User.email == email))
    stored_hash = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    password_is_valid = verify_password(payload.password.get_secret_value(), stored_hash)

    if user is None or not user.is_active or not password_is_valid:
        logger.warning("Authentication failed")
        raise _invalid_credentials()

    return user, create_access_token(str(user.id))


def token_expiration_seconds() -> int:
    return get_settings().access_token_expire_minutes * 60
