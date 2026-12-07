"""Environments API Router."""

from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import RequirePermission, get_current_user, get_db, resolve_optional_organization_id
from app.models.identity import User
from app.schemas.project_management import EnvironmentCreate, EnvironmentOut, EnvironmentUpdate
from app.services.project_service import ProjectService

router = APIRouter(prefix="/environments", tags=["Environments"])


@router.post("", response_model=EnvironmentOut, status_code=status.HTTP_201_CREATED)
def create_environment(
    env_in: EnvironmentCreate,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EnvironmentOut:
    """Create a new deployment Environment for a Project."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    project_service = ProjectService(db)
    project = project_service.get_project_by_id(
        env_in.project_id, user_id=current_user.id, organization_id=org_id
    )
    RequirePermission("project:write")(
        organization_id=project.organization_id, current_user=current_user, db=db
    )
    return project_service.create_environment(
        env_in, user_id=current_user.id, organization_id=org_id
    )


@router.get("", response_model=List[EnvironmentOut])
def list_environments(
    project_id: UUID,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[EnvironmentOut]:
    """List all Environments for a Project."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    project_service = ProjectService(db)
    return project_service.list_project_environments(
        project_id, user_id=current_user.id, organization_id=org_id
    )


@router.get("/{env_id}", response_model=EnvironmentOut)
def get_environment(
    env_id: UUID,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EnvironmentOut:
    """Get details for a specific environment."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    project_service = ProjectService(db)
    return project_service.get_environment_by_id(
        env_id, user_id=current_user.id, organization_id=org_id
    )


@router.put("/{env_id}", response_model=EnvironmentOut)
def update_environment(
    env_id: UUID,
    env_in: EnvironmentUpdate,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EnvironmentOut:
    """Update environment details."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    project_service = ProjectService(db)
    env = project_service.get_environment_by_id(
        env_id, user_id=current_user.id, organization_id=org_id
    )
    env_org_id = project_service.env_repo.get_organization_id_for_environment(env.id)
    RequirePermission("project:write")(
        organization_id=env_org_id, current_user=current_user, db=db
    )
    return project_service.update_environment(
        env_id, env_in, user_id=current_user.id, organization_id=org_id
    )


@router.delete("/{env_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_environment(
    env_id: UUID,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete an environment."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    project_service = ProjectService(db)
    env = project_service.get_environment_by_id(
        env_id, user_id=current_user.id, organization_id=org_id
    )
    env_org_id = project_service.env_repo.get_organization_id_for_environment(env.id)
    RequirePermission("project:write")(
        organization_id=env_org_id, current_user=current_user, db=db
    )
    project_service.delete_environment(
        env_id, user_id=current_user.id, organization_id=org_id
    )
