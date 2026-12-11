from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user, get_db
from backend.app.core.rate_limit import rate_limit
from backend.app.core.security import create_access_token
from backend.app.models import User
from backend.app.schemas.auth import (
    TokenResponse,
    UserLoginRequest,
    UserRegistrationRequest,
    UserResponse,
)
from backend.app.services.auth_service import (
    authenticate_user,
    register_user,
    token_expiration_seconds,
)

router = APIRouter(prefix="/auth")


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    payload: UserRegistrationRequest,
    _: None = Depends(rate_limit("auth.register")),
    db: Session = Depends(get_db),
) -> TokenResponse:
    user = register_user(payload, db)
    return TokenResponse(
        access_token=create_access_token(str(user.id)),
        expires_in=token_expiration_seconds(),
        user=user,
    )


@router.post("/login", response_model=TokenResponse)
def login(
    payload: UserLoginRequest,
    _: None = Depends(rate_limit("auth.login")),
    db: Session = Depends(get_db),
) -> TokenResponse:
    user, access_token = authenticate_user(payload, db)
    return TokenResponse(
        access_token=access_token,
        expires_in=token_expiration_seconds(),
        user=user,
    )


@router.get("/me", response_model=UserResponse)
def get_authenticated_user(
    current_user: User = Depends(get_current_user),
) -> User:
    return current_user
