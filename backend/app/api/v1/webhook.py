"""Generic Telemetry Webhook Router for External Real Applications."""

from typing import Any, Dict, Optional
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import RequirePermission, get_current_user, get_db, resolve_authorized_organization_id
from app.models.identity import User
from app.models.project_management import Project, Environment, Service, BusinessFlow
from app.models.telemetry import TelemetrySource
from app.schemas.telemetry import TelemetryIngestRequest, TelemetryIngestResponse
from app.services.telemetry_service import TelemetryCollectorService

router = APIRouter(prefix="/telemetry/webhook", tags=["Telemetry Webhook"])


class GenericWebhookPayload(BaseModel):
  organization_id: Optional[UUID] = Field(default=None, description="Target Workspace Organization ID")
  service: str = Field(default="default-service", description="Name of the service sending telemetry")
  event_type: str = Field(default="LOG", description="METRIC, TRACE, LOG, or SYNTHETIC")
  level: Optional[str] = Field(default="INFO", description="Log level: ERROR, WARN, INFO, DEBUG")
  message: Optional[str] = Field(default=None, description="Log message or span event title")
  latency_ms: Optional[float] = Field(default=None, description="Response latency in milliseconds")
  status_code: Optional[int] = Field(default=200, description="HTTP status code")
  error: Optional[str] = Field(default=None, description="Error message or exception details")
  metric_name: Optional[str] = Field(default=None, description="Name of performance metric")
  metric_value: Optional[float] = Field(default=None, description="Value of metric")
  trace_id: Optional[str] = Field(default=None, description="Distributed trace ID")
  span_id: Optional[str] = Field(default=None, description="Span ID")
  extra: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Additional custom metadata")


def get_or_create_service_context(
    db: Session, org_id: UUID, service_name: str
) -> tuple[UUID, UUID, UUID]:
  """Resolve or auto-provision Project -> Environment -> Service -> BusinessFlow for org."""
  # 1. Project
  proj = db.query(Project).filter(Project.organization_id == org_id).first()
  if not proj:
    proj = Project(
        id=uuid4(),
        organization_id=org_id,
        name="Production Workspace",
        description="Auto-provisioned default production workspace",
    )
    db.add(proj)
    db.flush()

  # 2. Environment
  env = db.query(Environment).filter(Environment.project_id == proj.id).first()
  if not env:
    env = Environment(
        id=uuid4(),
        project_id=proj.id,
        name="Production",
        environment_type="PROD",
    )
    db.add(env)
    db.flush()

  # 3. Service
  svc = (
      db.query(Service)
      .filter(Service.environment_id == env.id, Service.name == service_name)
      .first()
  )
  if not svc:
    svc = Service(
        id=uuid4(),
        environment_id=env.id,
        name=service_name,
        service_type="MICROSERVICE",
        criticality="HIGH",
        health_status="HEALTHY",
    )
    db.add(svc)
    db.flush()

  # 4. BusinessFlow
  flow = db.query(BusinessFlow).filter(BusinessFlow.environment_id == env.id).first()
  if not flow:
    flow = BusinessFlow(
        id=uuid4(),
        environment_id=env.id,
        name="Main Application Flow",
        description="Auto-provisioned primary business flow",
        sla_max_latency_ms=1000,
    )
    db.add(flow)
    db.flush()

  db.commit()
  return (svc.id, flow.id, proj.id)


def get_or_create_telemetry_source(db: Session, org_id: UUID) -> UUID:
  """Resolve or auto-provision default TelemetrySource for org."""
  src = db.query(TelemetrySource).filter(TelemetrySource.organization_id == org_id).first()
  if not src:
    src = TelemetrySource(
        id=uuid4(),
        organization_id=org_id,
        name="Generic Telemetry Ingestion Gateway",
        source_type="HTTP_INGESTION_GATEWAY",
        config_json={"integration": "webhook"},
        is_active=True,
    )
    db.add(src)
    db.commit()
  return src.id


@router.post(
    "",
    response_model=TelemetryIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest Real Application Telemetry via Generic Webhook",
)
async def ingest_generic_webhook(
    payload: GenericWebhookPayload,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryIngestResponse:
  """Accept real-time telemetry from any external application, normalize it, and ingest into RootGuard."""
  if organization_id and payload.organization_id and organization_id != payload.organization_id:
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Conflicting organization_id provided in query parameter and payload body.",
    )
  target_org_id = organization_id or payload.organization_id
  org_id = resolve_authorized_organization_id(target_org_id, current_user, db)
  RequirePermission("org:write")(
      organization_id=org_id, current_user=current_user, db=db
  )

  svc_id, flow_id, _ = get_or_create_service_context(db, org_id, payload.service)
  src_id = get_or_create_telemetry_source(db, org_id)

  level_str = (payload.level or "INFO").upper()
  is_error = level_str == "ERROR" or (payload.status_code and payload.status_code >= 400)

  ingest_req = TelemetryIngestRequest(
      source_id=src_id,
      service_id=svc_id,
      business_flow_id=flow_id,
      event_type=payload.event_type.upper(),
      metric_name=payload.metric_name or ("http_request_p99_latency_ms" if payload.latency_ms else None),
      metric_value=payload.metric_value or payload.latency_ms,
      unit="ms" if payload.latency_ms else None,
      latency_ms=int(payload.latency_ms) if payload.latency_ms is not None else None,
      error_count=1 if is_error else 0,
      request_count=1,
      status_code=payload.status_code or (500 if is_error else 200),
      trace_id=payload.trace_id or f"tr-{uuid4().hex[:12]}",
      span_id=payload.span_id or f"sp-{uuid4().hex[:8]}",
      payload_json={
          "message": payload.message or payload.error or "Telemetry event",
          "level": level_str,
          "error": payload.error,
          "extra": payload.extra or {},
      },
  )

  collector = TelemetryCollectorService(db)
  return await collector.ingest(ingest_req, organization_id=org_id)
