"""Demo Seed & Outage Scenario Endpoints (Sprint F5.15 Demo Hardening)."""

import uuid
from typing import Any, Dict, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Header, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import (
    RequirePermission,
    get_current_user,
    get_db,
    get_permitted_organization_ids,
    resolve_authorized_organization_id,
)
from app.core.config import is_production_like_environment, settings
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.project_management import (
    BusinessFlow,
    Environment,
    Project,
    Service,
    ServiceConnection,
)
from app.models.slo import SLODefinitionRecord
from app.models.telemetry import TelemetrySource

router = APIRouter(prefix="/demo", tags=["Demo Hardening"])


class DemoSeedResponse(BaseModel):
    """Schema for demo seed operation response."""

    status: str = Field(..., json_schema_extra={"example": "SUCCESS"})
    is_seeded: bool = Field(True, json_schema_extra={"example": True})
    organization_id: str
    project_id: str
    environment_id: str
    service_id: str
    service_name: str
    business_flow_id: str
    source_id: str
    slo_id: str
    topology_connections_count: int


class DemoOutageRequest(BaseModel):
    """Payload to trigger realistic payment-gateway failure telemetry."""

    latency_ms: float = Field(2580.0, json_schema_extra={"example": 2580.0})
    error_count: int = Field(24, json_schema_extra={"example": 24})
    status_code: int = Field(500, json_schema_extra={"example": 500})


@router.post(
    "/seed",
    response_model=DemoSeedResponse,
    status_code=status.HTTP_200_OK,
    summary="Idempotently seed demonstration environment entities for authenticated tenant",
)
def seed_demo_environment(
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    x_demo_mode: Optional[str] = Header(None),
) -> DemoSeedResponse:
    """Idempotent, tenant-isolated demo seed route creating Project, Environment, Service, BusinessFlow, TelemetrySource, SLO, and Topology graph."""
    # 1. Production/Staging Environment Restriction: Unconditional rejection regardless of DEBUG or superuser
    if is_production_like_environment(getattr(settings, "ENVIRONMENT", "development")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo seeding is strictly disabled in production environments.",
        )

    # 2. Resolve target organization without arbitrary selection
    permitted_org_ids = get_permitted_organization_ids(current_user, db)

    target_org_id: Optional[UUID] = None

    if organization_id is not None:
        # Explicit target supplied: validate against canonical authorization helper
        target_org_id = resolve_authorized_organization_id(organization_id, current_user, db)
    elif len(permitted_org_ids) == 1:
        # Single-tenant user with omitted target: auto-resolve single organization
        target_org_id = permitted_org_ids[0]
    elif len(permitted_org_ids) > 1:
        # Multi-org user without explicit target: fail closed
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="organization_id is required when user belongs to multiple organizations.",
        )
    else:
        # User has zero memberships: provision isolated demo organization below
        target_org_id = None

    if target_org_id is not None:
        # Enforce administrative permission on existing organization
        RequirePermission("org:write")(
            organization_id=target_org_id,
            current_user=current_user,
            db=db,
        )

        # Enforce Schema-Backed Demo Tenant Isolation:
        # Strictly require that the target organization has is_demo == True
        target_org = (
            db.query(Organization).filter(Organization.id == target_org_id).first()
        )
        if not target_org:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Target organization not found.",
            )
        if not target_org.is_demo:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot seed demo data into an ordinary organization. Demo seeding is strictly limited to designated demo organizations.",
            )
        org_id = target_org.id
    else:
        # Zero existing memberships: dedicated isolated demo organization provisioning flow
        org_id = None

    try:
        if org_id is None:
            # Dedicated isolated demo organization provisioning flow
            org = Organization(
                name=f"Demo-Org-{uuid.uuid4().hex[:4]}",
                slug=f"demo-org-{uuid.uuid4().hex[:4]}",
                is_demo=True,
            )
            db.add(org)
            db.flush()
            org_id = org.id

            role = Role(name="Owner", code="owner", organization_id=org_id)
            db.add(role)
            db.flush()

            mem = OrganizationMember(
                user_id=current_user.id, organization_id=org_id, role_id=role.id
            )
            db.add(mem)
            db.flush()

        # 2. Idempotent Project ("rootguard-enterprise")
        project = (
            db.query(Project)
            .filter(Project.organization_id == org_id, Project.name == "rootguard-enterprise")
            .first()
        )
        if not project:
            project = Project(
                organization_id=org_id,
                name="rootguard-enterprise",
                description="RootGuard Enterprise Core Architecture",
            )
            db.add(project)
            db.flush()

        # 3. Idempotent Environment ("production")
        env = (
            db.query(Environment)
            .filter(Environment.project_id == project.id, Environment.name == "production")
            .first()
        )
        if not env:
            env = Environment(
                project_id=project.id,
                name="production",
                environment_type="PROD",
                region="us-east-1",
            )
            db.add(env)
            db.flush()

        # 4. Idempotent Target Service ("payment-gateway") & Connected Services
        svc_payment = (
            db.query(Service)
            .filter(Service.environment_id == env.id, Service.name == "payment-gateway")
            .first()
        )
        if not svc_payment:
            svc_payment = Service(
                environment_id=env.id,
                name="payment-gateway",
                service_type="MICROSERVICE",
                criticality="CRITICAL",
                health_status="HEALTHY",
                endpoint_url="https://payment.enterprise.internal/v1/checkout",
            )
            db.add(svc_payment)

        svc_auth = (
            db.query(Service)
            .filter(Service.environment_id == env.id, Service.name == "auth-service")
            .first()
        )
        if not svc_auth:
            svc_auth = Service(
                environment_id=env.id,
                name="auth-service",
                service_type="MICROSERVICE",
                criticality="HIGH",
                health_status="HEALTHY",
                endpoint_url="https://auth.enterprise.internal/v1/verify",
            )
            db.add(svc_auth)

        svc_db = (
            db.query(Service)
            .filter(Service.environment_id == env.id, Service.name == "db-cluster")
            .first()
        )
        if not svc_db:
            svc_db = Service(
                environment_id=env.id,
                name="db-cluster",
                service_type="DATABASE",
                criticality="CRITICAL",
                health_status="HEALTHY",
                endpoint_url="postgresql://db.enterprise.internal:5432/main",
            )
            db.add(svc_db)

        db.flush()

        # 5. Idempotent Business Flow ("checkout-flow")
        flow = (
            db.query(BusinessFlow)
            .filter(BusinessFlow.environment_id == env.id, BusinessFlow.name == "checkout-flow")
            .first()
        )
        if not flow:
            flow = BusinessFlow(
                environment_id=env.id,
                name="checkout-flow",
                description="Core payment checkout transaction flow",
                sla_max_latency_ms=1000,
                status="ACTIVE",
                is_active=True,
            )
            db.add(flow)
            db.flush()

        # 6. Service Connections (Topology DAG: payment-gateway -> auth-service -> db-cluster)
        conn1 = (
            db.query(ServiceConnection)
            .filter(
                ServiceConnection.business_flow_id == flow.id,
                ServiceConnection.source_service_id == svc_payment.id,
                ServiceConnection.target_service_id == svc_auth.id,
            )
            .first()
        )
        if not conn1:
            conn1 = ServiceConnection(
                business_flow_id=flow.id,
                source_service_id=svc_payment.id,
                target_service_id=svc_auth.id,
                connection_type="HTTP",
            )
            db.add(conn1)

        conn2 = (
            db.query(ServiceConnection)
            .filter(
                ServiceConnection.business_flow_id == flow.id,
                ServiceConnection.source_service_id == svc_auth.id,
                ServiceConnection.target_service_id == svc_db.id,
            )
            .first()
        )
        if not conn2:
            conn2 = ServiceConnection(
                business_flow_id=flow.id,
                source_service_id=svc_auth.id,
                target_service_id=svc_db.id,
                connection_type="DATABASE",
            )
            db.add(conn2)

        db.flush()

        # 7. Idempotent Telemetry Source ("otel-collector-01")
        source = (
            db.query(TelemetrySource)
            .filter(
                TelemetrySource.organization_id == org_id,
                TelemetrySource.name == "otel-collector-01",
            )
            .first()
        )
        if not source:
            source = TelemetrySource(
                organization_id=org_id,
                name="otel-collector-01",
                source_type="OTLP",
                is_active=True,
            )
            db.add(source)
            db.flush()

        # 8. Idempotent SLO Definition ("Payment Gateway 99% Availability & Latency")
        slo_name = "Payment Gateway 99% Availability & Latency"
        slo = (
            db.query(SLODefinitionRecord)
            .filter(
                SLODefinitionRecord.organization_id == org_id,
                SLODefinitionRecord.slo_name == slo_name,
            )
            .first()
        )
        if not slo:
            slo = SLODefinitionRecord(
                organization_id=org_id,
                service_id=str(svc_payment.id),
                business_flow_id=str(flow.id),
                slo_name=slo_name,
                slo_type="ERROR_RATE",
                target_percentage=99.0,
                threshold_value=5.0,
                comparison_operator="<=",
                evaluation_window_minutes=43200,
                minimum_sample_count=5,
                status="ACTIVE",
            )
            db.add(slo)
            db.flush()

        topology_count = (
            db.query(ServiceConnection)
            .filter(ServiceConnection.business_flow_id == flow.id)
            .count()
        )

        db.commit()
    except Exception:
        db.rollback()
        raise

    return DemoSeedResponse(
        status="SUCCESS",
        is_seeded=True,
        organization_id=str(org_id),
        project_id=str(project.id),
        environment_id=str(env.id),
        service_id=str(svc_payment.id),
        service_name="payment-gateway",
        business_flow_id=str(flow.id),
        source_id=str(source.id),
        slo_id=str(slo.id),
        topology_connections_count=topology_count,
    )
