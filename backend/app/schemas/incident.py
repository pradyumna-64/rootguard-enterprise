"""Incident Intelligence Schemas & DTOs (Sprint 4.3.1 & 4.3.2)."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class IncidentType(str, Enum):
    AVAILABILITY = "AVAILABILITY"
    LATENCY_SLA = "LATENCY_SLA"
    ERROR_RATE = "ERROR_RATE"
    DEPENDENCY_CASCADE = "DEPENDENCY_CASCADE"
    SYSTEM_DEGRADATION = "SYSTEM_DEGRADATION"


class IncidentStatus(str, Enum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    INVESTIGATING = "INVESTIGATING"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class IncidentSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class IncidentPriority(str, Enum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class MetricProvenance(str, Enum):
    MEASURED_SLIDING_WINDOW = "MEASURED_SLIDING_WINDOW"
    FALLBACK_SINGLE_EVENT = "FALLBACK_SINGLE_EVENT"
    UNKNOWN = "UNKNOWN"


class CollectionStatus(str, Enum):
    COMPLETE = "COMPLETE"
    COMPLETE_WITH_WARNINGS = "COMPLETE_WITH_WARNINGS"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class IncidentContext(BaseModel):
    """Immutable DTO representing a generated incident lifecycle entity."""

    incident_id: UUID
    organization_id: UUID
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    business_flow_name: Optional[str] = None
    service_id: UUID
    service_name: str

    incident_title: str
    incident_description: str
    incident_type: IncidentType
    incident_status: IncidentStatus = IncidentStatus.OPEN
    incident_severity: IncidentSeverity
    incident_priority: IncidentPriority
    incident_source: str = "BUSINESS_RISK_ENGINE"

    business_risk_score: float
    affected_business_capabilities: List[str] = Field(default_factory=list)
    impacted_services: List[str] = Field(default_factory=list)

    recommended_owner: str  # e.g. "Identity & Access Management Team"
    correlation_key: Optional[str] = None
    parent_incident_id: Optional[UUID] = None

    generated_at: datetime
    error_rate_provenance: Optional[str] = "UNKNOWN"

    model_config = ConfigDict(from_attributes=True)


class IncidentEvidence(BaseModel):
    """Immutable DTO representing persisted diagnostic evidence for an incident."""

    evidence_id: UUID
    incident_id: UUID
    evidence_version: int = 1
    parent_evidence_id: Optional[UUID] = None

    organization_id: UUID
    environment_id: UUID
    business_flow_id: Optional[UUID] = None
    service_id: UUID

    evidence_timestamp: datetime
    integrity_hash: str

    telemetry_events: List[Dict[str, Any]] = Field(default_factory=list)
    trace_metadata: List[Dict[str, Any]] = Field(default_factory=list)
    log_metadata: List[Dict[str, Any]] = Field(default_factory=list)

    metrics_snapshot: Dict[str, Any] = Field(default_factory=dict)
    service_health_snapshot: Dict[str, Any] = Field(default_factory=dict)
    impact_snapshot: Dict[str, Any] = Field(default_factory=dict)
    business_risk_snapshot: Dict[str, Any] = Field(default_factory=dict)
    topology_snapshot: Dict[str, Any] = Field(default_factory=dict)

    related_services: List[str] = Field(default_factory=list)
    related_business_capabilities: List[str] = Field(default_factory=list)

    collection_status: CollectionStatus = CollectionStatus.COMPLETE
    provenance: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class IncidentGeneratorVerifyRequest(BaseModel):
    service_id: UUID
    organization_id: Optional[UUID] = None
    latency_ms: Optional[float] = 120.0
    status_code: Optional[int] = 200
    is_error: Optional[bool] = False
    reset_window: Optional[bool] = False


class IncidentGeneratorVerifyResponse(BaseModel):
    success: bool = True
    incident_created: bool
    creation_reason: str
    deduplication_result: str
    parent_incident_id: Optional[UUID] = None
    owner_resolution: str
    incident_context: Optional[IncidentContext] = None


class EvidenceVerifyRequest(BaseModel):
    service_id: UUID
    organization_id: Optional[UUID] = None
    latency_ms: Optional[float] = 500.0
    status_code: Optional[int] = 500
    is_error: Optional[bool] = True
    reset_window: Optional[bool] = True


class EvidenceVerifyResponse(BaseModel):
    success: bool = True
    evidence_created: bool
    collection_status: CollectionStatus
    collection_duration_ms: float
    integrity_hash: str
    snapshot_sizes: Dict[str, int] = Field(default_factory=dict)
    missing_sources: List[str] = Field(default_factory=list)
    evidence: Optional[IncidentEvidence] = None


class SummaryStatus(str, Enum):
    GENERATED = "GENERATED"
    CACHED = "CACHED"
    INTEGRITY_FAILED = "INTEGRITY_FAILED"


class SummaryQuality(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    DEGRADED = "DEGRADED"
    FAILED = "FAILED"


class EvidenceSummary(BaseModel):
    """Immutable DTO representing a structured, template-generated evidence summary for engineers."""

    summary_id: UUID
    incident_id: UUID
    evidence_id: UUID
    summary_version: int = 1
    template_version: str = "1.0"

    executive_summary: str
    technical_summary: str
    timeline_summary: List[Dict[str, Any]] = Field(default_factory=list)

    primary_service: str
    affected_services: List[str] = Field(default_factory=list)
    affected_business_capabilities: List[str] = Field(default_factory=list)

    health_summary: Dict[str, Any] = Field(default_factory=dict)
    impact_summary: Dict[str, Any] = Field(default_factory=dict)
    business_risk_summary: Dict[str, Any] = Field(default_factory=dict)
    topology_summary: Dict[str, Any] = Field(default_factory=dict)
    metrics_summary: Dict[str, Any] = Field(default_factory=dict)
    logs_summary: List[Dict[str, Any]] = Field(default_factory=list)
    traces_summary: List[Dict[str, Any]] = Field(default_factory=list)

    severity_summary: str
    escalation_summary: str

    integrity_verified: bool = True
    evidence_integrity_hash: str
    hash_verified_at: datetime
    verified_version: int

    summary_status: SummaryStatus = SummaryStatus.GENERATED
    summary_quality: SummaryQuality = SummaryQuality.COMPLETE
    generated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SummaryVerifyRequest(BaseModel):
    service_id: UUID
    organization_id: Optional[UUID] = None
    latency_ms: Optional[float] = 500.0
    status_code: Optional[int] = 500
    is_error: Optional[bool] = True
    reset_window: Optional[bool] = True


class SummaryVerifyResponse(BaseModel):
    success: bool = True
    summary_created: bool
    summary_generation_time_ms: float
    integrity_verified: bool
    summary_quality: SummaryQuality
    summary_size_bytes: int
    section_count: int = 11
    generation_steps: List[str] = Field(default_factory=list)
    summary: Optional[EvidenceSummary] = None

