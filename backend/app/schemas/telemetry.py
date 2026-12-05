"""Pydantic v2 Telemetry Module Schemas."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator


# --- Telemetry Source Schemas ---
class TelemetrySourceBase(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    source_type: str = Field(
        default="CUSTOM_WEBHOOK", description="OTLP, PROMETHEUS, CLOUDWATCH, CUSTOM_WEBHOOK"
    )
    is_active: bool = True
    config_json: Optional[Dict[str, Any]] = None


class TelemetrySourceCreate(TelemetrySourceBase):
    organization_id: UUID


class TelemetrySourceUpdate(BaseModel):
    name: Optional[str] = None
    source_type: Optional[str] = None
    is_active: Optional[bool] = None
    config_json: Optional[Dict[str, Any]] = None


class TelemetrySourceOut(TelemetrySourceBase):
    id: UUID
    organization_id: UUID
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Telemetry Ingest & Event Schemas ---
class TelemetryIngestRequest(BaseModel):
    source_id: UUID
    organization_id: Optional[UUID] = None
    service_id: Optional[UUID] = None
    business_flow_id: Optional[UUID] = None
    event_type: str = Field(
        default="METRIC", description="METRIC, TRACE, LOG, SYNTHETIC"
    )
    metric_name: Optional[str] = None
    metric_value: Optional[float] = None
    unit: Optional[str] = None
    latency_ms: Optional[float] = None
    error_count: Optional[int] = None
    request_count: Optional[int] = None
    status_code: Optional[int] = None
    trace_id: Optional[str] = None
    span_id: Optional[str] = None
    payload_json: Optional[Dict[str, Any]] = None
    timestamp: Optional[datetime] = None


class TelemetryEventOut(BaseModel):
    id: UUID
    organization_id: UUID
    source_id: UUID
    service_id: Optional[UUID] = None
    business_flow_id: Optional[UUID] = None
    event_type: str
    metric_name: Optional[str] = None
    metric_value: Optional[float] = None
    unit: Optional[str] = None
    latency_ms: Optional[float] = None
    error_count: Optional[int] = None
    request_count: Optional[int] = None
    status_code: Optional[int] = None
    trace_id: Optional[str] = None
    span_id: Optional[str] = None
    payload_json: Optional[Dict[str, Any]] = None
    timestamp: datetime
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Dead Letter Telemetry Schemas ---
class DeadLetterTelemetryOut(BaseModel):
    id: UUID
    organization_id: UUID
    source_id: Optional[UUID] = None
    raw_payload_json: Dict[str, Any]
    rejection_reason: str
    validation_rule_code: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Telemetry Ingestion Result & Statistics Schemas ---
class TelemetryIngestResponse(BaseModel):
    status: str  # "ACCEPTED" or "REJECTED_DLQ"
    event_id: Optional[UUID] = None
    dead_letter_id: Optional[UUID] = None
    message: str
    validation_rule_code: Optional[str] = None
    trace_id: Optional[str] = None
    request_id: Optional[str] = None


class TelemetryStatsOut(BaseModel):
    total_ingested: int
    validated_events: int
    dead_letter_events: int
    rejection_breakdown: Dict[str, int]


# --- Business Flow Mapper Schemas (Sprint 4.2.1) ---
class BusinessFlowMappingRequest(BaseModel):
    service_id: UUID
    event_type: str = Field(default="METRIC")
    metric_name: Optional[str] = None
    latency_ms: Optional[float] = None
    timestamp: Optional[datetime] = None


class BusinessFlowContext(BaseModel):
    """Contextualized Business Flow metadata packaging for downstream BFIE components."""

    event_id: UUID
    organization_id: UUID
    source_id: UUID

    environment_id: UUID
    environment_name: str
    environment_type: str

    service_id: UUID
    service_name: str
    service_type: str

    business_flow_id: UUID
    business_flow_name: str
    business_flow_version: int
    flow_sla_max_latency_ms: float

    associated_flow_ids: List[UUID] = Field(default_factory=list)
    associated_flow_names: List[str] = Field(default_factory=list)

    node_id: str
    node_name: str
    node_criticality: str
    is_entry_point: bool
    node_sla_latency_ms: Optional[float] = None

    upstream_node_ids: List[str] = Field(default_factory=list)
    downstream_node_ids: List[str] = Field(default_factory=list)

    mapping_status: str
    mapped_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BusinessFlowMapperVerifyResponse(BaseModel):
    success: bool = True
    mapped_context: BusinessFlowContext


# --- Service Health Engine Schemas (Sprint 4.2.2) ---
class ServiceHealthStatus(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    CRITICAL = "CRITICAL"
    UNKNOWN = "UNKNOWN"


class SLABudgetStatus(str, Enum):
    COMPLIANT = "COMPLIANT"
    WARNING = "WARNING"
    VIOLATED = "VIOLATED"


class ScoreTrend(str, Enum):
    IMPROVING = "IMPROVING"
    STABLE = "STABLE"
    DEGRADED = "DEGRADED"


class ServiceHealthContext(BaseModel):
    """Immutable DTO carrying real-time service health & SLA evaluation metrics for downstream engines."""

    service_id: UUID
    service_name: str
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    business_flow_name: Optional[str] = None

    health_status: ServiceHealthStatus
    health_score: float = Field(ge=0.0, le=100.0, description="Smoothed health score 0.0 to 100.0")
    raw_health_score: float = Field(ge=0.0, le=100.0, description="Instantaneous un-smoothed score")
    sla_status: SLABudgetStatus

    latency_current_ms: float
    latency_p95_ms: float
    error_rate_pct: float
    throughput_rpm: float

    score_trend: ScoreTrend = ScoreTrend.STABLE
    score_delta_5m: float = 0.0

    active_violations: List[str] = Field(default_factory=list)

    node_criticality: str
    evaluated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ServiceHealthVerifyRequest(BaseModel):
    service_id: UUID
    latency_ms: Optional[float] = 120.0
    status_code: Optional[int] = 200
    is_error: Optional[bool] = False
    reset_window: Optional[bool] = False


class ServiceHealthVerifyResponse(BaseModel):
    success: bool = True
    health_context: ServiceHealthContext


# --- Impact Analyzer Schemas (Sprint 4.2.3) ---
class ImpactSeverity(str, Enum):
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class BlastRadiusScope(str, Enum):
    LOCALIZED = "LOCALIZED"
    FLOW_LEVEL = "FLOW_LEVEL"
    MULTI_FLOW = "MULTI_FLOW"
    SYSTEM_WIDE = "SYSTEM_WIDE"


class ImpactTrend(str, Enum):
    EXPANDING = "EXPANDING"
    STABLE = "STABLE"
    CONTRACTING = "CONTRACTING"


class TraversalStep(BaseModel):
    node_id: str
    depth: int
    step_type: str  # SOURCE, DOWNSTREAM, UPSTREAM_ENTRY_POINT
    service_id: Optional[UUID] = None
    service_name: Optional[str] = None


class TraversalDetails(BaseModel):
    visited_nodes_count: int
    traversal_depth: int
    traversal_path: List[TraversalStep] = Field(default_factory=list)


class ImpactContext(BaseModel):
    """Immutable DTO capturing operational blast radius & topology dependency impact."""

    evaluation_id: UUID
    service_id: UUID
    service_name: str
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    business_flow_name: Optional[str] = None

    health_status: str
    health_score: float
    sla_status: str

    impact_severity: ImpactSeverity
    blast_radius_scope: BlastRadiusScope
    blast_radius_score: float = Field(ge=0.0, le=100.0, description="Blast radius magnitude score 0.0-100.0")

    entry_point_impacted: bool
    impacted_entry_point_nodes: List[str] = Field(default_factory=list)
    impacted_downstream_service_ids: List[UUID] = Field(default_factory=list)
    impacted_downstream_service_names: List[str] = Field(default_factory=list)
    impacted_upstream_service_ids: List[UUID] = Field(default_factory=list)

    affected_flow_ids: List[UUID] = Field(default_factory=list)
    affected_flow_names: List[str] = Field(default_factory=list)

    max_downstream_depth: int = 0
    propagation_factor: float = 1.0

    impact_trend: ImpactTrend = ImpactTrend.STABLE
    cascade_velocity_rpm: float = 0.0

    analyzed_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ImpactVerifyRequest(BaseModel):
    service_id: UUID
    latency_ms: Optional[float] = 120.0
    status_code: Optional[int] = 200
    is_error: Optional[bool] = False
    reset_window: Optional[bool] = False


class ImpactVerifyResponse(BaseModel):
    success: bool = True
    impact_context: ImpactContext
    traversal_details: TraversalDetails


# --- Business Risk Engine Schemas (Sprint 4.2.4) ---
class BusinessRiskLevel(str, Enum):
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class RecommendedEscalationLevel(str, Enum):
    NONE = "NONE"
    TEAM = "TEAM"
    MANAGER = "MANAGER"
    DIRECTOR = "DIRECTOR"
    EXECUTIVE = "EXECUTIVE"


class RiskTrend(str, Enum):
    INCREASING = "INCREASING"
    STABLE = "STABLE"
    DECREASING = "DECREASING"


class RiskContributor(BaseModel):
    factor: str
    weight: float
    contribution_score: float
    description: str


class RiskScoreBreakdown(BaseModel):
    blast_radius_score: float
    criticality_weight: float
    entry_point_factor: float
    multi_flow_factor: float
    sla_penalty_factor: float
    raw_unclipped_risk_score: float
    final_clipped_risk_score: float


class BusinessRiskContext(BaseModel):
    """Immutable DTO capturing business risk evaluation, impact levels, and escalation tiers."""

    evaluation_id: UUID
    organization_id: UUID
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    business_flow_name: Optional[str] = None
    service_id: UUID
    service_name: str

    health_status: str
    health_score: float
    impact_severity: str
    blast_radius_score: float

    business_risk_score: float = Field(ge=0.0, le=100.0, description="Business risk score 0.0 to 100.0")
    business_risk_level: BusinessRiskLevel
    business_priority: str  # P1, P2, P3, P4

    affected_business_capabilities: List[str] = Field(default_factory=list)
    customer_impact_level: str  # NONE, MINOR, MODERATE, MAJOR, SEVERE
    operational_impact_level: str  # LOCALIZED, DEGRADED, DISRUPTED, CRITICAL

    risk_contributors: List[RiskContributor] = Field(default_factory=list)
    recommended_escalation_level: RecommendedEscalationLevel

    risk_trend: RiskTrend = RiskTrend.STABLE
    risk_delta_5m: float = 0.0

    evaluated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RiskVerifyRequest(BaseModel):
    service_id: UUID
    latency_ms: Optional[float] = 120.0
    status_code: Optional[int] = 200
    is_error: Optional[bool] = False
    reset_window: Optional[bool] = False


class RiskVerifyResponse(BaseModel):
    success: bool = True
    business_risk_context: BusinessRiskContext
    score_breakdown: RiskScoreBreakdown


# --- External API Key Submission Schemas ---

class TelemetrySubmitRequest(BaseModel):
    """External telemetry submission schema authenticated via X-API-Key.

    Organization context is strictly resolved from the authenticated key, NOT trusted from the payload.
    """
    service_name: Optional[str] = Field(None, max_length=128, description="Target service name")
    service_id: Optional[UUID] = Field(None, description="Target service UUID")
    event_type: str = Field("LOG", description="METRIC, TRACE, LOG, or SYNTHETIC")
    metric_name: Optional[str] = Field(None, max_length=128, description="Name of the metric if METRIC event")
    metric_value: Optional[float] = Field(None, description="Quantitative value of the metric")
    unit: Optional[str] = Field("ms", max_length=32, description="Unit of measurement")
    latency_ms: Optional[float] = Field(None, ge=0.0, le=3600000.0, description="Response duration in milliseconds (0 to 3,600,000)")
    status_code: Optional[int] = Field(None, ge=100, le=599, description="HTTP status code (100 to 599)")
    error_count: Optional[int] = Field(None, ge=0, description="Error counter (>= 0)")
    request_count: Optional[int] = Field(1, ge=1, le=1000000, description="Total requests represented (>= 1)")
    trace_id: Optional[str] = Field(None, max_length=128, description="Distributed correlation trace ID")
    span_id: Optional[str] = Field(None, max_length=128, description="Distributed span ID")
    message: Optional[str] = Field(None, max_length=8192, description="Log message or event description")
    level: Optional[str] = Field("INFO", max_length=16, description="Log level: INFO, WARN, ERROR, DEBUG")
    timestamp: Optional[datetime] = Field(None, description="Event occurrence time (defaults to server receive time)")
    payload: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Arbitrary structured metadata")

    @field_validator("event_type")
    @classmethod
    def validate_event_type(cls, v: str) -> str:
        valid = {"METRIC", "TRACE", "LOG", "SYNTHETIC"}
        v_upper = v.strip().upper()
        if v_upper not in valid:
            raise ValueError(f"Invalid event_type '{v}'. Must be one of: {', '.join(sorted(valid))}")
        return v_upper


class TelemetrySubmitResponse(BaseModel):
    """Response returned upon accepting external telemetry via API key."""

    status: str = Field("ACCEPTED", description="Submission status")
    event_id: Optional[str] = Field(None, description="Generated telemetry event ID")
    organization_id: str = Field(..., description="Resolved tenant organization ID")
    service_id: str = Field(..., description="Resolved target service ID")
    event_type: str = Field(..., description="Normalized event type")
    timestamp: str = Field(..., description="Timestamp of the ingested event")
    message: str = Field("Telemetry accepted for processing", description="Status message")
    trace_id: Optional[str] = Field(None, description="Preserved trace correlation ID")
    request_id: Optional[str] = Field(None, description="Preserved HTTP request correlation ID")






