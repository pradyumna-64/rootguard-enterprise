"""Environments API Router."""

from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.identity import User
from app.schemas.project_management import EnvironmentCreate, EnvironmentOut, EnvironmentUpdate
from app.services.project_service import ProjectService

router = APIRouter(prefix="/environments", tags=["Environments"])


@router.post("", response_model=EnvironmentOut, status_code=status.HTTP_201_CREATED)
def create_environment(
    env_in: EnvironmentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EnvironmentOut:
    """Create a new deployment Environment for a Project."""
    project_service = ProjectService(db)
    return project_service.create_environment(env_in, user_id=current_user.id)


@router.get("", response_model=List[EnvironmentOut])
def list_environments(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[EnvironmentOut]:
    """List all Environments for a Project."""
    project_service = ProjectService(db)
    return project_service.list_project_environments(project_id)


@router.get("/{env_id}", response_model=EnvironmentOut)
def get_environment(
    env_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EnvironmentOut:
    """Get details for a specific environment."""
    project_service = ProjectService(db)
    return project_service.get_environment_by_id(env_id)


@router.put("/{env_id}", response_model=EnvironmentOut)
def update_environment(
    env_id: UUID,
    env_in: EnvironmentUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EnvironmentOut:
    """Update environment details."""
    project_service = ProjectService(db)
    return project_service.update_environment(env_id, env_in)


@router.delete("/{env_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_environment(
    env_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete an environment."""
    project_service = ProjectService(db)
    project_service.delete_environment(env_id)
