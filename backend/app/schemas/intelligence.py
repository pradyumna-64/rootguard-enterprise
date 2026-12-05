"""Pydantic schemas for Unified Enterprise Reliability Control Plane & Correlation Engine (Sprint F5.15)."""

from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class ReliabilityScoreOverviewResponse(BaseModel):
    """Response payload representing an organization's composite reliability health overview."""

    organization_id: str
    composite_score: float = Field(..., description="Deterministically bounded tenant reliability score (0.0 - 100.0)")
    healthy_slo_count: int
    at_risk_slo_count: int
    breaching_slo_count: int
    exhausted_slo_count: int
    active_incident_count: int
    pending_governance_count: int
    active_guardrail_count: int
    evaluated_at: str

    model_config = ConfigDict(from_attributes=True)


class CrossDomainCorrelationResponse(BaseModel):
    """Response payload for cross-domain entity correlation links."""

    id: str
    organization_id: str
    slo_id: Optional[str] = None
    incident_id: Optional[str] = None
    guardrail_id: Optional[str] = None
    correlation_type: str
    confidence_score: float
    created_at: str

    model_config = ConfigDict(from_attributes=True)


class BlastRadiusEvaluationResponse(BaseModel):
    """Response payload for multi-domain topology blast radius evaluation."""

    organization_id: str
    affected_services: List[str]
    direct_downstream_count: int
    indirect_downstream_count: int
    blast_radius_index: float = Field(..., description="Cycle-safe topology blast radius score")
    evaluated_at: str
