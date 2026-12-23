"""Organization Service Layer."""

import re
from typing import Any, Dict, List, Optional
from uuid import UUID
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.identity import Organization, OrganizationMember, Role, User
from app.repositories.identity import (
    AuditLogRepository,
    OrganizationRepository,
    RoleRepository,
    UserRepository,
)
from app.schemas.identity import OrganizationCreate, OrganizationInviteRequest


def slugify(text: str) -> str:
    """Generate a clean URL slug from text."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    return text


class OrganizationService:
    def __init__(self, db: Session):
        self.db = db
        self.org_repo = OrganizationRepository(db)
        self.user_repo = UserRepository(db)
        self.role_repo = RoleRepository(db)
        self.audit_repo = AuditLogRepository(db)

    def create_organization(
        self,
        org_in: OrganizationCreate,
        creator_user_id: UUID,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Organization:
        slug = org_in.slug or slugify(org_in.name)

        existing = self.org_repo.get_by_slug(slug)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Organization slug already exists. Please choose a different name or slug.",
            )

        org = Organization(name=org_in.name, slug=slug)
        created_org = self.org_repo.create(org)

        # Retrieve or create default System 'Admin' role
        admin_role = self.role_repo.get_or_create_default_role(
            code="org_admin", name="Organization Administrator"
        )

        # Assign creator as Organization Admin
        self.org_repo.add_member(
            organization_id=created_org.id,
            user_id=creator_user_id,
            role_id=admin_role.id,
        )

        # Enhanced Audit log
        self.audit_repo.log(
            action="ORGANIZATION_CREATED",
            resource_type="Organization",
            actor_id=creator_user_id,
            organization_id=created_org.id,
            resource_id=str(created_org.id),
            metadata={"name": created_org.name, "slug": created_org.slug},
            ip_address=ip_address,
            user_agent=user_agent,
        )

        return created_org

    def get_user_organizations(self, user_id: UUID) -> List[Organization]:
        return self.org_repo.get_user_organizations(user_id)

    def get_organization_by_id(self, org_id: UUID, user_id: UUID) -> Organization:
        member = self.org_repo.get_member(organization_id=org_id, user_id=user_id)
        if not member:
            user = self.user_repo.get_by_id(user_id)
            if not user or not user.is_superuser:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Not authorized to access this organization.",
                )

        org = self.org_repo.get_by_id(org_id)
        if not org:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Organization not found.",
            )
        return org

    def invite_member(
        self,
        org_id: UUID,
        invite_in: OrganizationInviteRequest,
        inviter_user_id: UUID,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> OrganizationMember:
        # Verify inviter belongs to org with admin rights or is superuser
        inviter_membership = self.org_repo.get_member(
            organization_id=org_id, user_id=inviter_user_id
        )
        if not inviter_membership:
            inviter = self.user_repo.get_by_id(inviter_user_id)
            if not inviter or not inviter.is_superuser:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not belong to this organization.",
                )

        # Retrieve target user by email
        invited_user = self.user_repo.get_by_email(invite_in.email)
        if not invited_user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"User with email '{invite_in.email}' is not registered yet.",
            )

        # Check if user is already a member
        existing_member = self.org_repo.get_member(
            organization_id=org_id, user_id=invited_user.id
        )
        if existing_member:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User is already a member of this organization.",
            )

        # Retrieve target role by code
        role = self.role_repo.get_or_create_default_role(
            code=invite_in.role_code, name=invite_in.role_code.replace("_", " ").title()
        )

        member = self.org_repo.add_member(
            organization_id=org_id, user_id=invited_user.id, role_id=role.id
        )

        # Enhanced Audit log
        self.audit_repo.log(
            action="MEMBER_INVITED",
            resource_type="OrganizationMember",
            actor_id=inviter_user_id,
            organization_id=org_id,
            resource_id=str(member.id),
            metadata={
                "invited_user_id": str(invited_user.id),
                "invited_email": invited_user.email,
                "role_code": invite_in.role_code,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )

        return member

    def update_organization(
        self, org_id: UUID, name: Optional[str], user_id: UUID
    ) -> Organization:
        org = self.get_organization_by_id(org_id, user_id)
        if name:
            org.name = name
        return self.org_repo.update(org)

    def delete_organization(self, org_id: UUID, user_id: UUID) -> None:
        org = self.get_organization_by_id(org_id, user_id)
        self.org_repo.delete(org)
