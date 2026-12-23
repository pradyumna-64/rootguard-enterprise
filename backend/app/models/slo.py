"""SQLAlchemy models for Enterprise SLO Management & Error Budget Policy Engine (Sprint F5.14)."""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import (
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


def current_utc_time() -> datetime:
    return datetime.now(timezone.utc)


class SLODefinitionRecord(Base):
    """SQLAlchemy model representing a tenant-isolated Service Level Objective (SLO) target definition."""

    __tablename__ = "slo_definitions"
    __table_args__ = (
        UniqueConstraint("organization_id", "slo_name", name="uq_slo_org_name"),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"SLO-{uuid.uuid4().hex[:8].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    service_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    business_flow_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    slo_name: Mapped[str] = mapped_column(String(128), nullable=False)
    slo_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # AVAILABILITY, LATENCY, ERROR_RATE, CUSTOM
    target_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=99.9)
    threshold_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    comparison_operator: Mapped[str] = mapped_column(String(16), nullable=False, default="<=")
    evaluation_window_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=43200)  # 30 days
    minimum_sample_count: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")  # ACTIVE, DISABLED
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_utc_time,
        onupdate=current_utc_time,
        nullable=False,
    )


class ErrorBudgetEvaluationRecord(Base):
    """SQLAlchemy model representing a deterministic error budget & burn-rate evaluation snapshot."""

    __tablename__ = "error_budget_evaluations"

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"EBE-{uuid.uuid4().hex[:8].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slo_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("slo_definitions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    total_events_measured: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bad_events_measured: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    allowed_failure_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.001)
    observed_failure_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    remaining_budget_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    burn_rate_short_window: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)  # 1h
    burn_rate_long_window: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)   # 6h
    effective_burn_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)    # max(1h, 6h)
    previous_budget_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    budget_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="INSUFFICIENT_DATA"
    )  # INSUFFICIENT_DATA, HEALTHY, AT_RISK, BREACHING, EXHAUSTED
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )

    # Relationships
    slo: Mapped["SLODefinitionRecord"] = relationship("SLODefinitionRecord")


class ReliabilityPolicyRecord(Base):
    """SQLAlchemy model representing an automated or HITL reliability policy linking SLO state to RootGuard actions."""

    __tablename__ = "reliability_policies"

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"RLP-{uuid.uuid4().hex[:8].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slo_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("slo_definitions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    policy_name: Mapped[str] = mapped_column(String(128), nullable=False)
    trigger_budget_status: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # AT_RISK, BREACHING, EXHAUSTED
    action_type: Mapped[str] = mapped_column(
        String(64), nullable=False
    )  # ADVISORY_ALERT, RECOMMEND_GUARDRAIL_REVIEW, ELEVATE_GOVERNANCE_RISK
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PROPOSED"
    )  # PROPOSED, APPROVED, REJECTED, ACTIVE, DEACTIVATED
    reviewer: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    justification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_utc_time,
        onupdate=current_utc_time,
        nullable=False,
    )

    # Relationships
    slo: Mapped["SLODefinitionRecord"] = relationship("SLODefinitionRecord")
