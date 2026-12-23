"""Remediation Execution Record Database Model (Sprint F5.12)."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class RemediationExecutionRecord(Base):
    """SQLAlchemy model representing a simulated remediation execution lifecycle record."""

    __tablename__ = "remediation_execution_records"

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"REM-EXEC-{uuid.uuid4().hex[:8].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    incident_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    remediation_plan_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    governance_request_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="PENDING",
        index=True,
    )
    current_step: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    total_steps: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )
    step_details: Mapped[Optional[Any]] = mapped_column(
        JSON,
        nullable=True,
    )
    execution_logs: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    health_verification_status: Mapped[Optional[str]] = mapped_column(
        String(32),
        nullable=True,
    )
    health_score_post: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
    )
    verification_started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_heartbeat: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_error: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    retry_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    max_retries: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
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
