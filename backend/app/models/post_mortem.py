"""SQLAlchemy models for Post-Mortem Reports and Preventive Guardrails (Sprint F5.13)."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def generate_uuid_str() -> str:
    return str(uuid.uuid4())


def current_utc_time() -> datetime:
    return datetime.now(timezone.utc)


class PostMortemRecord(Base):
    """SQLAlchemy model representing an automated post-mortem report."""

    __tablename__ = "post_mortem_reports"

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"PM-REPORT-{uuid.uuid4().hex[:8].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    mttd_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    mttr_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    mttv_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    remediation_duration_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    governance_latency_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    executive_summary: Mapped[str] = mapped_column(Text, nullable=False)
    root_cause_retrospective: Mapped[str] = mapped_column(Text, nullable=False)
    timeline_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False)
    report_integrity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )

    # Relationships
    incident: Mapped["IncidentRecord"] = relationship("IncidentRecord")


class PreventiveGuardrailRecord(Base):
    """SQLAlchemy model representing a synthesized preventive guardrail rule."""

    __tablename__ = "preventive_guardrails"
    __table_args__ = (
        UniqueConstraint("organization_id", "rule_signature", name="uq_pgr_org_signature"),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"PGR-{uuid.uuid4().hex[:8].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_incident_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("incidents.id", ondelete="SET NULL"),
        nullable=True,
    )
    service_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    business_flow_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    rule_signature: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    guardrail_name: Mapped[str] = mapped_column(String(128), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(128), nullable=False)
    comparison_operator: Mapped[str] = mapped_column(String(16), nullable=False)
    threshold_value: Mapped[float] = mapped_column(Float, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    expected_prevention_benefit: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.85)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False, default="HIGH")
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PROPOSED"
    )  # PROPOSED, HUMAN_REVIEW, APPROVED, REJECTED, ACTIVE, DEACTIVATED
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reviewer: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    justification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    governance_request_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("governance_approval_requests.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_utc_time,
        onupdate=current_utc_time,
        nullable=False,
    )


class GuardrailEvaluationRecord(Base):
    """SQLAlchemy model representing an advisory telemetry evaluation record."""

    __tablename__ = "guardrail_evaluations"

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"PGE-{uuid.uuid4().hex[:8].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    guardrail_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("preventive_guardrails.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    telemetry_source_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    evaluation_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="SIMULATED_ADVISORY"
    )
    eval_result: Mapped[str] = mapped_column(
        String(32), nullable=False, default="NO_MATCH"
    )  # MATCH, NO_MATCH
    metric_value_observed: Mapped[float] = mapped_column(Float, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )
