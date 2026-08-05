"""Services API Router."""

from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.identity import User
from app.schemas.project_management import ServiceCreate, ServiceOut
from app.services.project_service import ProjectService

router = APIRouter(prefix="/services", tags=["Services"])


@router.post("", response_model=ServiceOut, status_code=status.HTTP_201_CREATED)
def create_service(
    service_in: ServiceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ServiceOut:
    """Register a new software Service within an Environment."""
    project_service = ProjectService(db)
    return project_service.create_service(service_in, user_id=current_user.id)


@router.get("", response_model=List[ServiceOut])
def list_services(
    environment_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ServiceOut]:
    """List all registered Services for an Environment."""
    project_service = ProjectService(db)
    return project_service.list_environment_services(environment_id)
