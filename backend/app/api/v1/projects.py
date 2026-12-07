"""Projects API Router."""

from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    RequirePermission,
    get_current_user,
    get_db,
    resolve_authorized_organization_id,
    resolve_optional_organization_id,
)
from app.models.identity import User
from app.schemas.project_management import ProjectCreate, ProjectOut, ProjectUpdate
from app.services.project_service import ProjectService

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    project_in: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectOut:
    """Create a new Project within an Organization."""
    target_org_id = resolve_authorized_organization_id(project_in.organization_id, current_user, db)
    RequirePermission("project:write")(organization_id=target_org_id, current_user=current_user, db=db)
    project_service = ProjectService(db)
    return project_service.create_project(project_in, user_id=current_user.id)


@router.get("", response_model=List[ProjectOut])
def list_projects(
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ProjectOut]:
    """List all Projects in an Organization."""
    target_org_id = resolve_authorized_organization_id(organization_id, current_user, db)
    RequirePermission("project:read")(organization_id=target_org_id, current_user=current_user, db=db)
    project_service = ProjectService(db)
    return project_service.list_organization_projects(target_org_id, user_id=current_user.id)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project_by_id(
    project_id: UUID,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectOut:
    """Get project details by ID."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    project_service = ProjectService(db)
    project = project_service.get_project_by_id(
        project_id, user_id=current_user.id, organization_id=org_id
    )
    RequirePermission("project:read")(organization_id=project.organization_id, current_user=current_user, db=db)
    return project


@router.put("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: UUID,
    project_in: ProjectUpdate,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectOut:
    """Update project details."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    project_service = ProjectService(db)
    project = project_service.get_project_by_id(
        project_id, user_id=current_user.id, organization_id=org_id
    )
    RequirePermission("project:write")(organization_id=project.organization_id, current_user=current_user, db=db)
    return project_service.update_project(
        project_id, project_in, user_id=current_user.id, organization_id=org_id
    )


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: UUID,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete a project."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    project_service = ProjectService(db)
    project = project_service.get_project_by_id(
        project_id, user_id=current_user.id, organization_id=org_id
    )
    RequirePermission("project:write")(organization_id=project.organization_id, current_user=current_user, db=db)
    project_service.delete_project(
        project_id, user_id=current_user.id, organization_id=org_id
    )
