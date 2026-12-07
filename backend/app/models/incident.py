"""Incident Database Model (Sprint F5.7)."""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class IncidentRecord(Base):
    """SQLAlchemy model representing an active or historical incident."""

    __tablename__ = "incidents"
    __table_args__ = (
        Index(
            "uq_active_incident_per_service",
            "organization_id",
            "service_id",
            unique=True,
            postgresql_where=text("status IN ('OPEN', 'ACKNOWLEDGED', 'INVESTIGATING') AND dedup_enforced = true"),
            sqlite_where=text("status IN ('OPEN', 'ACKNOWLEDGED', 'INVESTIGATING') AND dedup_enforced = 1"),
        ),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"INC-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:16].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    service_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("services.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    service_name: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        default="payment-gateway",
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    description: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    severity: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="HIGH",
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="OPEN",
        index=True,
    )
    p99_latency_ms: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=450.0,
    )
    error_rate: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=2.5,
    )
    error_rate_provenance: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="UNKNOWN",
        server_default="UNKNOWN",
    )
    dedup_enforced: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    acknowledged_by: Mapped[Optional[str]] = mapped_column(
        String(128),
        nullable=True,
    )
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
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
