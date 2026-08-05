"""Projects API Router."""

from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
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
    project_service = ProjectService(db)
    return project_service.create_project(project_in, user_id=current_user.id)


@router.get("", response_model=List[ProjectOut])
def list_projects(
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ProjectOut]:
    """List all Projects in an Organization."""
    project_service = ProjectService(db)
    return project_service.list_organization_projects(organization_id, user_id=current_user.id)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project_by_id(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectOut:
    """Get project details by ID."""
    project_service = ProjectService(db)
    return project_service.get_project_by_id(project_id, user_id=current_user.id)


@router.put("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: UUID,
    project_in: ProjectUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectOut:
    """Update project details."""
    project_service = ProjectService(db)
    return project_service.update_project(project_id, project_in, user_id=current_user.id)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete a project."""
    project_service = ProjectService(db)
    project_service.delete_project(project_id, user_id=current_user.id)
