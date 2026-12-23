"""Authentication Service Layer."""

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import UUID
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_password_hash,
    verify_password,
)
from app.models.identity import User
from app.repositories.identity import (
    AuditLogRepository,
    RefreshTokenRepository,
    RoleRepository,
    UserRepository,
)
from app.schemas.identity import Token, UserCreate, UserLogin


class AuthService:
    def __init__(self, db: Session):
        self.db = db
        self.user_repo = UserRepository(db)
        self.token_repo = RefreshTokenRepository(db)
        self.role_repo = RoleRepository(db)
        self.audit_repo = AuditLogRepository(db)

    def register_user(
        self,
        user_in: UserCreate,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> User:
        existing = self.user_repo.get_by_email(user_in.email)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User with this email already exists.",
            )

        hashed_pwd = get_password_hash(user_in.password)
        user = User(
            email=user_in.email,
            hashed_password=hashed_pwd,
            full_name=user_in.full_name,
        )
        created_user = self.user_repo.create(user)

        # Auto-provision dedicated organization for newly registered user
        from app.models.identity import Organization, OrganizationMember, Role
        import re
        raw_org_name = getattr(user_in, "organization_name", None) or f"{user_in.full_name or 'User'}'s Organization"
        slug_base = re.sub(r'[^a-z0-9]+', '-', raw_org_name.lower()).strip('-')
        slug = f"{slug_base}-{str(created_user.id)[:8]}"
        new_org = Organization(name=raw_org_name, slug=slug)
        self.db.add(new_org)
        self.db.commit()
        self.db.refresh(new_org)

        role = Role(name="Owner", code="owner", organization_id=new_org.id)
        self.db.add(role)
        self.db.commit()
        self.db.refresh(role)

        mem = OrganizationMember(user_id=created_user.id, organization_id=new_org.id, role_id=role.id)
        self.db.add(mem)
        self.db.commit()

        # Enhanced Audit log
        self.audit_repo.log(
            action="USER_REGISTERED",
            resource_type="User",
            actor_id=created_user.id,
            resource_id=str(created_user.id),
            metadata={"email": created_user.email, "full_name": created_user.full_name},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return created_user

    def authenticate_user(
        self,
        credentials: UserLogin,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> tuple[User, Token]:
        user = self.user_repo.get_by_email(credentials.email)
        if not user or not verify_password(credentials.password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect email or password.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Inactive user account.",
            )

        access_token = create_access_token(subject=user.id)
        refresh_token_str, expires_at = create_refresh_token(subject=user.id)

        # Persist refresh token
        self.token_repo.create(
            user_id=user.id, token=refresh_token_str, expires_at=expires_at
        )

        # Enhanced Audit log
        self.audit_repo.log(
            action="USER_LOGIN",
            resource_type="User",
            actor_id=user.id,
            resource_id=str(user.id),
            metadata={"email": user.email, "auth_method": "password"},
            ip_address=ip_address,
            user_agent=user_agent,
        )

        token_obj = Token(
            access_token=access_token,
            refresh_token=refresh_token_str,
            token_type="bearer",
        )
        return user, token_obj

    def refresh_access_token(self, refresh_token_str: str) -> Token:
        payload = decode_token(refresh_token_str)
        if not payload or payload.get("type") != "refresh":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired refresh token.",
            )

        user_id_str = payload.get("sub")
        if not user_id_str:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token payload.",
            )

        db_token = self.token_repo.get_by_token(refresh_token_str)
        if (
            not db_token
            or db_token.is_revoked
            or db_token.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc)
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token revoked or expired.",
            )

        user_id = UUID(user_id_str)
        user = self.user_repo.get_by_id(user_id)
        if not user or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found or inactive.",
            )

        # Issue new access token and new refresh token (token rotation)
        self.token_repo.revoke(db_token)

        new_access_token = create_access_token(subject=user.id)
        new_refresh_token_str, new_expires_at = create_refresh_token(subject=user.id)

        self.token_repo.create(
            user_id=user.id, token=new_refresh_token_str, expires_at=new_expires_at
        )

        return Token(
            access_token=new_access_token,
            refresh_token=new_refresh_token_str,
            token_type="bearer",
        )

    def logout(
        self,
        refresh_token_str: Optional[str],
        user_id: UUID,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        if refresh_token_str:
            db_token = self.token_repo.get_by_token(refresh_token_str)
            if db_token and not db_token.is_revoked:
                self.token_repo.revoke(db_token)

        self.audit_repo.log(
            action="USER_LOGOUT",
            resource_type="User",
            actor_id=user_id,
            resource_id=str(user_id),
            metadata={"status": "revoked_session"},
            ip_address=ip_address,
            user_agent=user_agent,
        )
