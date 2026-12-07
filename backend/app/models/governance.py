"""Governance & Policy Audit Database Models (Sprint F5.8)."""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class GovernanceApprovalRequest(Base):
    """SQLAlchemy model representing a Human-in-the-Loop approval request."""

    __tablename__ = "governance_approval_requests"

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"REQ-APP-{uuid.uuid4().hex[:6].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    incident_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="INC-9041",
        index=True,
    )
    service_name: Mapped[Optional[str]] = mapped_column(
        String(128),
        nullable=True,
    )
    remediation_plan_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="rem-plan-9041",
    )
    action_title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        default="Recycle Stale DB Connection Pool Allocations",
    )
    risk_level: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="HIGH",
    )
    sign_off_level: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="SRE_MANAGER",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="PENDING_APPROVAL",
        index=True,
    )
    reviewer: Mapped[Optional[str]] = mapped_column(
        String(128),
        nullable=True,
    )
    justification: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class GovernanceAuditLog(Base):
    """SQLAlchemy model representing an append-only audit event log."""

    __tablename__ = "governance_audit_logs"

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"AUD-LOG-{uuid.uuid4().hex[:6].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="POLICY_EVALUATION",
        index=True,
    )
    incident_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )
    actor: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        default="RootGuard Policy Engine",
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    hmac_signature: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        default="a8f5f167f44f4964e6c998dee827110c",
    )
    previous_hmac_signature: Mapped[Optional[str]] = mapped_column(
        String(128),
        nullable=True,
    )
    is_legacy: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    chain_sequence: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        index=True,
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
