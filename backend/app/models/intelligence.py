"""SQLAlchemy models for Unified Enterprise Reliability Control Plane & Correlation Engine (Sprint F5.15)."""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def current_utc_time() -> datetime:
    return datetime.now(timezone.utc)


class ReliabilityScoreSnapshotRecord(Base):
    """SQLAlchemy model representing a deterministic composite tenant reliability score snapshot."""

    __tablename__ = "reliability_score_snapshots"

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"RSS-{uuid.uuid4().hex[:8].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    composite_score: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    healthy_slo_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    at_risk_slo_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    breaching_slo_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exhausted_slo_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active_incident_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pending_governance_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active_guardrail_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )


class CrossDomainCorrelationRecord(Base):
    """SQLAlchemy model linking SLO error budget breaches, active incidents, and preventive guardrails."""

    __tablename__ = "cross_domain_correlations"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "slo_id",
            "incident_id",
            "guardrail_id",
            "correlation_type",
            name="uq_cdc_org_slo_inc_gr",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"CDC-{uuid.uuid4().hex[:8].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slo_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("slo_definitions.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    incident_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    guardrail_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("preventive_guardrails.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    correlation_type: Mapped[str] = mapped_column(
        String(64), nullable=False
    )  # SLO_INCIDENT_LINK, INCIDENT_GUARDRAIL_LINK, SLO_GUARDRAIL_DEFENSE
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )
