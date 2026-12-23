"""Governance Pydantic Schemas (Sprint F5.8)."""

from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class GovernanceDecisionRequest(BaseModel):
    """Pydantic payload for submitting an approval or rejection decision."""

    decision: str = Field(..., description="Decision choice: APPROVE or REJECT")
    reviewer: Optional[str] = Field("Alex Chen (Lead SRE)", description="Reviewer digital identity")
    justification: Optional[str] = Field("Decision processed following automated policy evaluation.", description="Reviewer justification")


class ApprovalRequestResponse(BaseModel):
    """Pydantic model representing an HITL approval request."""

    id: str
    incident_id: str
    service_name: Optional[str] = None
    remediation_plan_id: str
    action_title: str
    risk_level: str
    sign_off_level: str
    status: str
    reviewer: Optional[str] = None
    justification: Optional[str] = None
    created_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class AuditEventResponse(BaseModel):
    """Pydantic model representing an audit event log."""

    id: str
    event_type: str
    incident_id: Optional[str] = None
    actor: str
    description: str
    hmac_signature: str
    previous_hmac_signature: Optional[str] = None
    is_legacy: bool = False
    chain_sequence: Optional[int] = None
    timestamp: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class AuditVerificationStatus:
    VALID = "VALID"
    LEGACY_UNVERIFIED = "LEGACY_UNVERIFIED"
    INVALID_SIGNATURE = "INVALID_SIGNATURE"
    BROKEN_CHAIN = "BROKEN_CHAIN"
    MISSING_PREDECESSOR = "MISSING_PREDECESSOR"
    ORDER_VIOLATION = "ORDER_VIOLATION"
    CROSS_TENANT_REFERENCE = "CROSS_TENANT_REFERENCE"
    ROOT_INVALID = "ROOT_INVALID"


class AuditLogVerificationDetail(BaseModel):
    """Detailed verification record for an individual audit log."""

    audit_id: str
    chain_sequence: Optional[int] = None
    status: str
    is_legacy: bool = False
    detail: str


class AuditChainVerificationResponse(BaseModel):
    """Response payload for audit chain verification requests."""

    organization_id: str
    total_logs_checked: int
    verified_count: int
    legacy_count: int
    chain_valid: bool
    status: str
    corrupted_log_ids: list[str] = []
    details: list[AuditLogVerificationDetail] = []

