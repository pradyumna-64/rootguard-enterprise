"""Pydantic v2 Telemetry Module Schemas."""

from datetime import datetime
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


class TelemetryStatsOut(BaseModel):
    total_ingested: int
    validated_events: int
    dead_letter_events: int
    rejection_breakdown: Dict[str, int]
