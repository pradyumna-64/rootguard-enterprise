"""Pydantic schemas for Post-Mortem Reports and Preventive Guardrails (Sprint F5.13)."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class PostMortemTimelineItem(BaseModel):
    """Pydantic schema representing a single chronological event item in a post-mortem timeline."""

    timestamp: str
    event_type: str
    description: str
    actor: str
    hmac_signature: Optional[str] = None


class PreventiveGuardrailResponse(BaseModel):
    """Pydantic model representing a preventive guardrail rule."""

    id: str
    organization_id: str
    source_incident_id: Optional[str] = None
    service_id: Optional[str] = None
    business_flow_id: Optional[str] = None
    rule_signature: str
    guardrail_name: str
    metric_name: str
    comparison_operator: str
    threshold_value: float
    rationale: str
    expected_prevention_benefit: str
    confidence_score: float
    risk_level: str
    status: str
    occurrence_count: int = 1
    reviewer: Optional[str] = None
    justification: Optional[str] = None
    governance_request_id: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class PostMortemReportResponse(BaseModel):
    """Pydantic model representing a complete post-mortem retrospective report."""

    id: str
    organization_id: str
    incident_id: str
    mttd_seconds: float
    mttr_seconds: float
    mttv_seconds: float
    remediation_duration_seconds: float
    governance_latency_seconds: float
    executive_summary: str
    root_cause_retrospective: str
    timeline: List[PostMortemTimelineItem] = Field(default_factory=list)
    report_integrity_hash: str
    recommended_guardrails: List[PreventiveGuardrailResponse] = Field(default_factory=list)
    created_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class GuardrailDecisionRequest(BaseModel):
    """Pydantic payload for submitting an approval or rejection decision for a guardrail proposal."""

    decision: str = Field(..., description="Decision choice: APPROVE or REJECT")
    reviewer: Optional[str] = Field("Alex Chen (Lead SRE)", description="Reviewer digital identity")
    justification: Optional[str] = Field("Preventive guardrail rule evaluated and approved following post-mortem analysis.", description="Reviewer justification")


class GuardrailEvaluationResponse(BaseModel):
    """Pydantic model representing an advisory telemetry evaluation record."""

    id: str
    organization_id: str
    guardrail_id: str
    telemetry_source_id: Optional[str] = None
    evaluation_mode: str
    eval_result: str
    metric_value_observed: float
    evaluated_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)
