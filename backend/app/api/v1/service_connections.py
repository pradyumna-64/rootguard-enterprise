"""Service Connections API Router."""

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
from app.schemas.project_management import ServiceConnectionCreate, ServiceConnectionOut
from app.services.flow_service import BusinessFlowService

router = APIRouter(prefix="/service-connections", tags=["Service Connections"])


@router.post("", response_model=ServiceConnectionOut, status_code=status.HTTP_201_CREATED)
def create_service_connection(
    conn_in: ServiceConnectionCreate,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ServiceConnectionOut:
    """Create a new directional dependency connection between two Services in a Business Flow."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    flow_service = BusinessFlowService(db)
    flow = flow_service.get_flow_by_id(
        conn_in.business_flow_id, user_id=current_user.id, organization_id=org_id
    )
    flow_org_id = flow_service.flow_repo.get_organization_id_for_business_flow(flow.id)
    RequirePermission("service:write")(organization_id=flow_org_id, current_user=current_user, db=db)
    return flow_service.create_connection(
        conn_in, user_id=current_user.id, organization_id=org_id
    )


@router.get("", response_model=List[ServiceConnectionOut])
def list_service_connections(
    business_flow_id: UUID,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ServiceConnectionOut]:
    """List all Service Connections (Edges) for a Business Flow."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    flow_service = BusinessFlowService(db)
    flow = flow_service.get_flow_by_id(
        business_flow_id, user_id=current_user.id, organization_id=org_id
    )
    flow_org_id = flow_service.flow_repo.get_organization_id_for_business_flow(flow.id)
    RequirePermission("service:read")(organization_id=flow_org_id, current_user=current_user, db=db)
    return flow_service.list_flow_connections(
        business_flow_id, user_id=current_user.id, organization_id=org_id
    )
