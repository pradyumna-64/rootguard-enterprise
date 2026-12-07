"""Service Topology API Routes (Sprint F5.7)."""

from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, resolve_optional_organization_id
from app.models.identity import User
from app.models.project_management import Environment, Project, Service, ServiceConnection
from app.schemas.topology import (
    TopologyEdgeResponse,
    TopologyGraphResponse,
    TopologyNodeResponse,
)

router = APIRouter(prefix="/topology", tags=["Service Topology"])


@router.get(
    "/map",
    response_model=TopologyGraphResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Service Topology Graph Map",
)
def get_topology_map(
    environment_id: Optional[str] = Query(None, description="Optional environment filter"),
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TopologyGraphResponse:
    """Retrieve full service node graph and dependency connection edges filtered by tenant organization."""
    target_org_id = resolve_optional_organization_id(organization_id, current_user, db)

    if not current_user.memberships and not current_user.is_superuser:
        return TopologyGraphResponse(nodes=[], edges=[], environment=environment_id or "production")

    org_ids = [m.organization_id for m in current_user.memberships]

    services_query = (
        db.query(Service)
        .join(Environment, Service.environment_id == Environment.id)
        .join(Project, Environment.project_id == Project.id)
    )

    if target_org_id:
        services_query = services_query.filter(Project.organization_id == target_org_id)
    else:
        services_query = services_query.filter(Project.organization_id.in_(org_ids))

    if environment_id:
        services_query = services_query.filter(Service.environment_id == environment_id)

    services = services_query.all()
    if not services:
        return TopologyGraphResponse(nodes=[], edges=[], environment=environment_id or "production")

    service_ids = [svc.id for svc in services]

    connections = (
        db.query(ServiceConnection)
        .filter(
            (ServiceConnection.source_service_id.in_(service_ids))
            | (ServiceConnection.target_service_id.in_(service_ids))
        )
        .all()
    )

    nodes: List[TopologyNodeResponse] = []
    for svc in services:
        upstreams = [str(conn.source_service_id) for conn in connections if str(conn.target_service_id) == str(svc.id)]
        downstreams = [str(conn.target_service_id) for conn in connections if str(conn.source_service_id) == str(svc.id)]

        nodes.append(
            TopologyNodeResponse(
                id=str(svc.id),
                name=svc.name,
                type="SERVICE",
                tier=svc.tier if hasattr(svc, "tier") and svc.tier else 1,
                environment="production",
                status=svc.status if hasattr(svc, "status") and svc.status else "HEALTHY",
                latency_ms=None,
                p99_latency_ms=None,
                sla_latency_target_ms=None,
                error_rate=None,
                rps=None,
                upstream_ids=upstreams,
                downstream_ids=downstreams,
            )
        )

    edges: List[TopologyEdgeResponse] = []
    for conn in connections:
        edges.append(
            TopologyEdgeResponse(
                id=str(conn.id),
                source=str(conn.source_service_id),
                target=str(conn.target_service_id),
                rps=None,
                error_rate=None,
                latency_ms=None,
                status="HEALTHY",
            )
        )

    return TopologyGraphResponse(nodes=nodes, edges=edges, environment=environment_id or "production")

