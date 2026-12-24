"""Remediation Execution Pydantic Schemas (Sprint F5.12)."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class RemediationExecutionResponse(BaseModel):
    """Pydantic model representing a simulated remediation execution record."""

    id: str
    organization_id: str
    incident_id: str
    remediation_plan_id: str
    governance_request_id: str
    status: str
    current_step: int
    total_steps: int
    step_details: Optional[Any] = None
    execution_logs: Optional[str] = None
    health_verification_status: Optional[str] = None
    health_score_post: Optional[float] = None
    verification_started_at: Optional[str] = None
    verification_deadline_at: Optional[datetime] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    last_heartbeat: Optional[str] = None
    last_error: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class RemediationRetryRequest(BaseModel):
    """Pydantic model for requesting a retry of a failed remediation execution."""

    reason: Optional[str] = Field("Manual operator retry request", description="Reason for triggering retry")


class RemediationExecutionStateResponse(BaseModel):
    """Pydantic model representing aggregated execution state for an incident."""

    execution_id: Optional[str] = None
    incident_id: str
    remediation_plan_id: Optional[str] = None
    governance_request_id: Optional[str] = None
    status: str = "NONE"
    current_step: int = 0
    total_steps: int = 0
    step_details: Optional[Any] = None
    health_verification_status: Optional[str] = None
    health_score_post: Optional[float] = None
    incident_status: Optional[str] = None
    p99_latency_ms: Optional[float] = None
    error_rate: Optional[float] = None
    governance_status: Optional[str] = None
    reviewer: Optional[str] = None
    completed_at: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3
    last_error: Optional[str] = None
    started_at: Optional[str] = None
    verification_started_at: Optional[str] = None
    verification_deadline_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

