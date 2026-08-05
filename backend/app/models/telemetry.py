"""SQLAlchemy 2.0 Telemetry Module Models."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def generate_uuid() -> uuid.UUID:
    return uuid.uuid4()


def current_utc_time() -> datetime:
    return datetime.now(timezone.utc)


class TelemetrySource(Base):
    """External or Internal Telemetry Ingestion Source Configuration."""

    __tablename__ = "telemetry_sources"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="CUSTOM_WEBHOOK"
    )  # OTLP, PROMETHEUS, CLOUDWATCH, CUSTOM_WEBHOOK
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    config_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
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
    organization: Mapped["Organization"] = relationship("Organization")
    events: Mapped[list["TelemetryEvent"]] = relationship(
        "TelemetryEvent", back_populates="source", cascade="all, delete-orphan"
    )


class TelemetryEvent(Base):
    """Canonical Validated and Normalized Telemetry Event Record."""

    __tablename__ = "telemetry_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("telemetry_sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    service_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("services.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    business_flow_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("business_flows.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )  # METRIC, TRACE, LOG, SYNTHETIC
    metric_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    metric_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    request_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    trace_id: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, index=True
    )
    span_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    payload_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )

    # Relationships
    source: Mapped["TelemetrySource"] = relationship(
        "TelemetrySource", back_populates="events"
    )


class DeadLetterTelemetry(Base):
    """Dead Letter Queue Record for Malformed or Invalid Ingested Telemetry."""

    __tablename__ = "dead_letter_telemetry"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("telemetry_sources.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    raw_payload_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    rejection_reason: Mapped[str] = mapped_column(String(512), nullable=False)
    validation_rule_code: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True
    )  # MALFORMED_PAYLOAD, UNSUPPORTED_TELEMETRY_TYPE, INVALID_TIMESTAMP, NEGATIVE_LATENCY, DUPLICATE_EVENT, MISSING_SERVICE_ID, MISSING_BUSINESS_FLOW_ID
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )
