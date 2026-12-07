"""Organizations API Endpoints Router."""

from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import RequirePermission, enforce_not_demo_viewer, get_current_user, get_db
from app.models.identity import User
from app.schemas.identity import (
    OrganizationCreate,
    OrganizationInviteRequest,
    OrganizationInviteResponse,
    OrganizationOut,
    OrganizationUpdate,
)
from app.services.org_service import OrganizationService

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.post("", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
def create_organization(
    org_in: OrganizationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationOut:
    """Create a new tenant Organization and set current user as Organization Admin."""
    enforce_not_demo_viewer(
        current_user,
        db,
        detail="Demo viewer accounts cannot create organizations.",
    )
    org_service = OrganizationService(db)
    return org_service.create_organization(org_in, creator_user_id=current_user.id)


@router.get("", response_model=List[OrganizationOut])
def list_user_organizations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[OrganizationOut]:
    """Retrieve all Organizations that the authenticated user belongs to."""
    org_service = OrganizationService(db)
    return org_service.get_user_organizations(user_id=current_user.id)


@router.get(
    "/{org_id}",
    response_model=OrganizationOut,
    dependencies=[Depends(RequirePermission("org:read"))],
)
def get_organization_by_id(
    org_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationOut:
    """Retrieve details for a specific Organization if the user is a member with read permission."""
    org_service = OrganizationService(db)
    return org_service.get_organization_by_id(org_id=org_id, user_id=current_user.id)


@router.put(
    "/{org_id}",
    response_model=OrganizationOut,
    dependencies=[Depends(RequirePermission("org:write"))],
)
def update_organization(
    org_id: UUID,
    org_in: OrganizationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationOut:
    """Update Organization details."""
    org_service = OrganizationService(db)
    return org_service.update_organization(
        org_id=org_id, name=org_in.name, user_id=current_user.id
    )


@router.delete(
    "/{org_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(RequirePermission("org:write"))],
)
def delete_organization(
    org_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete an Organization."""
    org_service = OrganizationService(db)
    org_service.delete_organization(org_id=org_id, user_id=current_user.id)


@router.post(
    "/{org_id}/invite",
    response_model=OrganizationInviteResponse,
    dependencies=[Depends(RequirePermission("org:write"))],
)
def invite_user_to_organization(
    org_id: UUID,
    invite_in: OrganizationInviteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationInviteResponse:
    """Invite an existing registered user to an Organization with a designated Role."""
    org_service = OrganizationService(db)
    member = org_service.invite_member(
        org_id=org_id, invite_in=invite_in, inviter_user_id=current_user.id
    )
    return OrganizationInviteResponse(
        message="User successfully invited and added to organization.",
        organization_id=org_id,
        invited_email=invite_in.email,
        role_code=invite_in.role_code,
    )
