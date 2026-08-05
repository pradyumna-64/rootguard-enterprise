"""Repository abstractions for Identity Module models."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.identity import (
    AuditLog,
    Organization,
    OrganizationMember,
    Permission,
    RefreshToken,
    Role,
    User,
)


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: UUID) -> Optional[User]:
        stmt = (
            select(User)
            .execution_options(populate_existing=True)
            .options(
                joinedload(User.organization_memberships)
                .joinedload(OrganizationMember.organization),
                joinedload(User.organization_memberships)
                .joinedload(OrganizationMember.role)
                .joinedload(Role.permissions),
            )
            .where(User.id == user_id)
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_by_email(self, email: str) -> Optional[User]:
        stmt = select(User).where(User.email == email)
        return self.db.execute(stmt).scalar_one_or_none()

    def create(self, user: User) -> User:
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user


class OrganizationRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, org_id: UUID) -> Optional[Organization]:
        stmt = select(Organization).where(Organization.id == org_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_slug(self, slug: str) -> Optional[Organization]:
        stmt = select(Organization).where(Organization.slug == slug)
        return self.db.execute(stmt).scalar_one_or_none()

    def create(self, org: Organization) -> Organization:
        self.db.add(org)
        self.db.commit()
        self.db.refresh(org)
        return org

    def update(self, org: Organization) -> Organization:
        self.db.commit()
        self.db.refresh(org)
        return org

    def delete(self, org: Organization) -> None:
        self.db.delete(org)
        self.db.commit()

    def add_member(
        self, organization_id: UUID, user_id: UUID, role_id: UUID
    ) -> OrganizationMember:
        member = OrganizationMember(
            organization_id=organization_id, user_id=user_id, role_id=role_id
        )
        self.db.add(member)
        self.db.commit()
        self.db.refresh(member)
        return member

    def get_user_organizations(self, user_id: UUID) -> List[Organization]:
        stmt = (
            select(Organization)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == user_id)
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_member(
        self, organization_id: UUID, user_id: UUID
    ) -> Optional[OrganizationMember]:
        stmt = (
            select(OrganizationMember)
            .options(joinedload(OrganizationMember.role).joinedload(Role.permissions))
            .where(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.user_id == user_id,
            )
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()


class RoleRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_code(
        self, code: str, organization_id: Optional[UUID] = None
    ) -> Optional[Role]:
        stmt = (
            select(Role)
            .options(joinedload(Role.permissions))
            .where(Role.code == code)
        )
        if organization_id:
            stmt = stmt.where(
                (Role.organization_id == organization_id) | (Role.organization_id.is_(None))
            )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def get_or_create_default_role(self, code: str, name: str) -> Role:
        role = self.get_by_code(code)
        if not role:
            role = Role(name=name, code=code, is_system_role=True)
            self.db.add(role)
            self.db.commit()
            self.db.refresh(role)
        return role


class RefreshTokenRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, user_id: UUID, token: str, expires_at: datetime) -> RefreshToken:
        refresh_token = RefreshToken(
            user_id=user_id, token=token, expires_at=expires_at
        )
        self.db.add(refresh_token)
        self.db.commit()
        self.db.refresh(refresh_token)
        return refresh_token

    def get_by_token(self, token: str) -> Optional[RefreshToken]:
        stmt = select(RefreshToken).where(RefreshToken.token == token)
        return self.db.execute(stmt).scalar_one_or_none()

    def revoke(self, refresh_token: RefreshToken) -> None:
        refresh_token.is_revoked = True
        self.db.commit()


class AuditLogRepository:
    def __init__(self, db: Session):
        self.db = db

    def log(
        self,
        action: str,
        resource_type: str,
        actor_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
        resource_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> AuditLog:
        audit_entry = AuditLog(
            action=action,
            resource_type=resource_type,
            actor_id=actor_id,
            organization_id=organization_id,
            resource_id=resource_id,
            metadata_json=metadata or {},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.db.add(audit_entry)
        self.db.commit()
        return audit_entry
