"""Business Flows API Router."""

from typing import Any, Dict, List
from uuid import UUID
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.identity import User
from app.schemas.project_management import BusinessFlowCreate, BusinessFlowOut, BusinessFlowUpdate
from app.services.flow_service import BusinessFlowService

router = APIRouter(prefix="/business-flows", tags=["Business Flows"])


@router.post("", response_model=BusinessFlowOut, status_code=status.HTTP_201_CREATED)
def create_business_flow(
    flow_in: BusinessFlowCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessFlowOut:
    """Create a new Business Flow within an Environment."""
    flow_service = BusinessFlowService(db)
    return flow_service.create_business_flow(flow_in, user_id=current_user.id)


@router.get("", response_model=List[BusinessFlowOut])
def list_business_flows(
    environment_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[BusinessFlowOut]:
    """List all Business Flows for an Environment."""
    flow_service = BusinessFlowService(db)
    return flow_service.list_environment_flows(environment_id)


@router.get("/{flow_id}", response_model=BusinessFlowOut)
def get_business_flow(
    flow_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessFlowOut:
    """Retrieve details and graph layout JSON for a specific Business Flow."""
    flow_service = BusinessFlowService(db)
    return flow_service.get_flow_by_id(flow_id)


@router.put("/{flow_id}", response_model=BusinessFlowOut)
def update_business_flow(
    flow_id: UUID,
    flow_in: BusinessFlowUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessFlowOut:
    """Update Business Flow parameters or visual graph layout JSON."""
    flow_service = BusinessFlowService(db)
    return flow_service.update_flow(flow_id, flow_in, user_id=current_user.id)


@router.delete("/{flow_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_business_flow(
    flow_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete a Business Flow."""
    flow_service = BusinessFlowService(db)
    flow_service.delete_flow(flow_id, user_id=current_user.id)
