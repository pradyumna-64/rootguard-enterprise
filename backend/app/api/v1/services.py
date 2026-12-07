"""Services API Router."""

from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    RequirePermission,
    get_current_user,
    get_db,
    resolve_optional_organization_id,
)
from app.models.identity import User
from app.schemas.project_management import ServiceCreate, ServiceOut
from app.services.project_service import ProjectService

router = APIRouter(prefix="/services", tags=["Services"])


@router.post("", response_model=ServiceOut, status_code=status.HTTP_201_CREATED)
def create_service(
    service_in: ServiceCreate,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ServiceOut:
    """Register a new software Service within an Environment."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    project_service = ProjectService(db)
    env = project_service.get_environment_by_id(
        service_in.environment_id, user_id=current_user.id, organization_id=org_id
    )
    env_org_id = project_service.env_repo.get_organization_id_for_environment(env.id)
    RequirePermission("service:write")(organization_id=env_org_id, current_user=current_user, db=db)
    return project_service.create_service(
        service_in, user_id=current_user.id, organization_id=org_id
    )


@router.get("", response_model=List[ServiceOut])
def list_services(
    environment_id: UUID,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ServiceOut]:
    """List all registered Services for an Environment."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    project_service = ProjectService(db)
    env = project_service.get_environment_by_id(
        environment_id, user_id=current_user.id, organization_id=org_id
    )
    env_org_id = project_service.env_repo.get_organization_id_for_environment(env.id)
    RequirePermission("service:read")(organization_id=env_org_id, current_user=current_user, db=db)
    return project_service.list_environment_services(
        environment_id, user_id=current_user.id, organization_id=org_id
    )
