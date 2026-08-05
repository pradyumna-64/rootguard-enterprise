"""Authentication API Endpoints Router."""

from typing import Dict, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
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
async def login_user(
    request: Request,
    db: Session = Depends(get_db),
) -> Token:
    """Authenticate user credentials (supports both JSON and OAuth2 Form Data for Swagger UI)."""
    auth_service = AuthService(db)
    content_type = request.headers.get("content-type", "").lower()

    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        email = str(form.get("username", ""))
        password = str(form.get("password", ""))
    else:
        try:
            body = await request.json()
            email = str(body.get("email", body.get("username", "")))
            password = str(body.get("password", ""))
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid login payload. Send JSON or Form data.",
            )

    if not email or not password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Both email/username and password are required.",
        )

    credentials = UserLogin(email=email, password=password)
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
) -> Dict[str, str]:
    """Revoke user session and refresh token."""
    auth_service = AuthService(db)
    refresh_str = refresh_in.refresh_token if refresh_in else None
    auth_service.logout(refresh_token_str=refresh_str, user_id=current_user.id)
    return {"message": "Successfully logged out."}
