"""Incident Evidence SQLAlchemy Model (Sprint 4.3.2)."""

import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, JSON
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db.session import Base

from sqlalchemy.types import TypeDecorator, String as StringType

class GUID(TypeDecorator):
    """Platform-independent GUID type.
    Uses PostgreSQL's UUID type, otherwise uses String(36).
    """
    impl = StringType(36)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(UUID(as_uuid=True))
        else:
            return dialect.type_descriptor(StringType(36))

    def process_bind_param(self, value, dialect):
        if value is None:
            return value
        return str(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return value
        if not isinstance(value, uuid.UUID):
            try:
                return uuid.UUID(str(value))
            except Exception:
                return value
        return value

# Dialect-agnostic types for cross-database compatibility (PostgreSQL + SQLite test suite)
JSON_TYPE = JSONB().with_variant(JSON, "sqlite")
UUID_TYPE = GUID()



class IncidentEvidence(Base):
    __tablename__ = "incident_evidence"

    evidence_id = Column(UUID_TYPE, primary_key=True, default=uuid.uuid4)
    incident_id = Column(UUID_TYPE, nullable=False, index=True)
    evidence_version = Column(Integer, nullable=False, default=1)
    parent_evidence_id = Column(UUID_TYPE, ForeignKey("incident_evidence.evidence_id"), nullable=True)

    organization_id = Column(UUID_TYPE, nullable=False, index=True)
    environment_id = Column(UUID_TYPE, nullable=False)
    business_flow_id = Column(UUID_TYPE, nullable=True, index=True)
    service_id = Column(UUID_TYPE, nullable=False, index=True)

    evidence_timestamp = Column(DateTime(timezone=True), nullable=False)
    integrity_hash = Column(String(64), nullable=False, index=True)

    telemetry_events = Column(JSON_TYPE, nullable=False, default=list)
    trace_metadata = Column(JSON_TYPE, nullable=False, default=list)
    log_metadata = Column(JSON_TYPE, nullable=False, default=list)

    metrics_snapshot = Column(JSON_TYPE, nullable=False, default=dict)
    service_health_snapshot = Column(JSON_TYPE, nullable=False, default=dict)
    impact_snapshot = Column(JSON_TYPE, nullable=False, default=dict)
    business_risk_snapshot = Column(JSON_TYPE, nullable=False, default=dict)
    topology_snapshot = Column(JSON_TYPE, nullable=False, default=dict)

    related_services = Column(JSON_TYPE, nullable=False, default=list)
    related_business_capabilities = Column(JSON_TYPE, nullable=False, default=list)

    collection_status = Column(String(30), nullable=False, default="COMPLETE")
    provenance = Column(JSON_TYPE, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)


class IncidentSummary(Base):
    """Incident Summary SQLAlchemy Model (Sprint 4.3.3)."""

    __tablename__ = "incident_summaries"

    summary_id = Column(UUID_TYPE, primary_key=True, default=uuid.uuid4)
    incident_id = Column(UUID_TYPE, nullable=False, index=True)
    evidence_id = Column(UUID_TYPE, ForeignKey("incident_evidence.evidence_id", ondelete="CASCADE"), nullable=False, index=True)

    summary_version = Column(Integer, nullable=False, default=1)
    template_version = Column(String(20), nullable=False, default="1.0")

    executive_summary = Column(String, nullable=False)
    technical_summary = Column(String, nullable=False)
    timeline_summary = Column(JSON_TYPE, nullable=False, default=list)

    primary_service = Column(String(255), nullable=False, index=True)
    affected_services = Column(JSON_TYPE, nullable=False, default=list)
    affected_business_capabilities = Column(JSON_TYPE, nullable=False, default=list)

    health_summary = Column(JSON_TYPE, nullable=False, default=dict)
    impact_summary = Column(JSON_TYPE, nullable=False, default=dict)
    business_risk_summary = Column(JSON_TYPE, nullable=False, default=dict)
    topology_summary = Column(JSON_TYPE, nullable=False, default=dict)
    metrics_summary = Column(JSON_TYPE, nullable=False, default=dict)
    logs_summary = Column(JSON_TYPE, nullable=False, default=list)
    traces_summary = Column(JSON_TYPE, nullable=False, default=list)

    severity_summary = Column(String(50), nullable=False)
    escalation_summary = Column(String(50), nullable=False)

    integrity_verified = Column(Boolean, nullable=False, default=True)
    evidence_integrity_hash = Column(String(64), nullable=False)
    hash_verified_at = Column(DateTime(timezone=True), nullable=False)
    verified_version = Column(Integer, nullable=False, default=1)

    summary_status = Column(String(30), nullable=False, default="GENERATED")
    summary_quality = Column(String(30), nullable=False, default="COMPLETE")
    generated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

