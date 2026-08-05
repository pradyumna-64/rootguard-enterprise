"""Authentication API Endpoints Router."""

from typing import Optional
from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.identity import User
from app.schemas.identity import RefreshTokenRequest, Token, UserCreate, UserLogin, UserOut
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_user(
    user_in: UserCreate, db: Session = Depends(get_db)
) -> UserOut:
    """Register a new user account."""
    auth_service = AuthService(db)
    user = auth_service.register_user(user_in)
    return user


@router.post("/login", response_model=Token)
def login_user(
    credentials: UserLogin, db: Session = Depends(get_db)
) -> Token:
    """Authenticate user credentials and return access + refresh tokens."""
    auth_service = AuthService(db)
    _, token = auth_service.authenticate_user(credentials)
    return token


@router.post("/refresh", response_model=Token)
def refresh_token(
    refresh_in: RefreshTokenRequest, db: Session = Depends(get_db)
) -> Token:
    """Exchange a valid refresh token for a new access + refresh token pair."""
    auth_service = AuthService(db)
    return auth_service.refresh_access_token(refresh_in.refresh_token)


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    refresh_in: Optional[RefreshTokenRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Revoke user session and refresh token."""
    auth_service = AuthService(db)
    refresh_str = refresh_in.refresh_token if refresh_in else None
    auth_service.logout(refresh_token_str=refresh_str, user_id=current_user.id)
    return {"message": "Successfully logged out."}
