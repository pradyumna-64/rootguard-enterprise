"""FastAPI Dependency Injection Helpers & Permission Middleware."""

from typing import Generator, Optional
from uuid import UUID
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.security import decode_token
from app.db.session import SessionLocal
from app.models.identity import User
from app.repositories.identity import OrganizationRepository, UserRepository

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)
http_bearer_scheme = HTTPBearer(auto_error=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session for request scope."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    db: Session = Depends(get_db),
    token_oauth2: Optional[str] = Depends(oauth2_scheme),
    token_bearer: Optional[HTTPAuthorizationCredentials] = Depends(http_bearer_scheme),
) -> User:
    """Extract and validate JWT access token to retrieve current User."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    token = token_oauth2 or (token_bearer.credentials if token_bearer else None)
    if not token:
        raise credentials_exception

    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise credentials_exception

    user_id_str: Optional[str] = payload.get("sub")
    if not user_id_str:
        raise credentials_exception

    try:
        user_id = UUID(user_id_str)
    except ValueError:
        raise credentials_exception

    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    if not user or not user.is_active:
        raise credentials_exception

    return user


class RequirePermission:
    """Permission Middleware dependency verifying user permissions within an Organization scope."""

    def __init__(self, required_permission: str):
        self.required_permission = required_permission

    def __call__(
        self,
        org_id: UUID,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> bool:
        if current_user.is_superuser:
            return True

        org_repo = OrganizationRepository(db)
        member = org_repo.get_member(organization_id=org_id, user_id=current_user.id)
        if not member or not member.role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized for this organization.",
            )

        # Admin role implicitly granted all permissions within organization
        if member.role.code == "org_admin":
            return True

        # Check explicit permission code matching
        permission_codes = {p.code for p in member.role.permissions}
        if self.required_permission not in permission_codes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: '{self.required_permission}'.",
            )

        return True
