"""Pydantic schemas for Enterprise SLO Management & Error Budget Policy Engine (Sprint F5.14)."""

from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class SLODefinitionCreate(BaseModel):
    """Payload for creating a new SLO definition."""

    slo_name: str = Field(..., max_length=128, description="Unique SLO name")
    slo_type: str = Field(..., description="AVAILABILITY, LATENCY, ERROR_RATE, CUSTOM")
    target_percentage: float = Field(99.9, ge=50.0, le=99.999, description="Target availability/compliance percentage")
    service_id: Optional[str] = None
    business_flow_id: Optional[str] = None
    threshold_value: Optional[float] = Field(None, description="Latency or custom threshold value")
    comparison_operator: str = Field("<=", description="Operator: <=, <, >=, >, ==")
    evaluation_window_minutes: int = Field(43200, ge=60, description="Rolling window in minutes (43200 = 30 days)")
    minimum_sample_count: int = Field(10, ge=1, description="Minimum samples required for valid evaluation")


class SLODefinitionResponse(BaseModel):
    """Pydantic model representing an SLO target definition."""

    id: str
    organization_id: str
    service_id: Optional[str] = None
    business_flow_id: Optional[str] = None
    slo_name: str
    slo_type: str
    target_percentage: float
    threshold_value: Optional[float] = None
    comparison_operator: str
    evaluation_window_minutes: int
    minimum_sample_count: int
    status: str
    version: int
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class ErrorBudgetEvaluationResponse(BaseModel):
    """Pydantic model representing a deterministic error budget & burn-rate evaluation snapshot."""

    id: str
    organization_id: str
    slo_id: str
    total_events_measured: int
    bad_events_measured: int
    allowed_failure_rate: float
    observed_failure_rate: float
    remaining_budget_percentage: float
    burn_rate_short_window: float
    burn_rate_long_window: float
    effective_burn_rate: float
    previous_budget_status: Optional[str] = None
    budget_status: str
    evaluated_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class ReliabilityPolicyResponse(BaseModel):
    """Pydantic model representing a reliability policy rule."""

    id: str
    organization_id: str
    slo_id: str
    policy_name: str
    trigger_budget_status: str
    action_type: str
    status: str
    reviewer: Optional[str] = None
    justification: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class ReliabilityPolicyDecisionRequest(BaseModel):
    """Payload for submitting an approval decision for a reliability policy proposal."""

    decision: str = Field(..., description="Decision choice: APPROVE or REJECT")
    reviewer: Optional[str] = Field("Alex Chen (Lead SRE)", description="Reviewer digital identity")
    justification: Optional[str] = Field("Reliability policy evaluated and approved following SLO burn-rate review.", description="Reviewer justification")
