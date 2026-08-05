"""Service Connections API Router."""

from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.identity import User
from app.schemas.project_management import ServiceConnectionCreate, ServiceConnectionOut
from app.services.flow_service import BusinessFlowService

router = APIRouter(prefix="/service-connections", tags=["Service Connections"])


@router.post("", response_model=ServiceConnectionOut, status_code=status.HTTP_201_CREATED)
def create_service_connection(
    conn_in: ServiceConnectionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ServiceConnectionOut:
    """Create a new directional dependency connection between two Services in a Business Flow."""
    flow_service = BusinessFlowService(db)
    return flow_service.create_connection(conn_in, user_id=current_user.id)


@router.get("", response_model=List[ServiceConnectionOut])
def list_service_connections(
    business_flow_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ServiceConnectionOut]:
    """List all Service Connections (Edges) for a Business Flow."""
    flow_service = BusinessFlowService(db)
    return flow_service.list_flow_connections(business_flow_id)
