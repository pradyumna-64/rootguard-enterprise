"""SQLAlchemy 2.0 Telemetry Job Record Model for Sprint F5.11 Asynchronous Processing."""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def generate_uuid() -> uuid.UUID:
    return uuid.uuid4()


def current_utc_time() -> datetime:
    return datetime.now(timezone.utc)


class TelemetryJobRecord(Base):
    """Tracks asynchronous processing lifecycle and stage checkpoints for closed-loop telemetry jobs."""

    __tablename__ = "telemetry_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("telemetry_events.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(50), default="QUEUED", index=True, nullable=False
    )
    stage: Mapped[str] = mapped_column(
        String(50), default="HEALTH_CHECK", nullable=False
    )
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Stage-level Idempotency & Checkpoint Markers
    incident_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    rca_session_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    remediation_plan_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    governance_request_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_utc_time,
        onupdate=current_utc_time,
        nullable=False,
    )
    last_heartbeat: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_utc_time,
        onupdate=current_utc_time,
        nullable=False,
        index=True,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    event: Mapped["TelemetryEvent"] = relationship("TelemetryEvent")
    organization: Mapped["Organization"] = relationship("Organization")
