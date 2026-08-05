"""SQLAlchemy 2.0 Project Management & Business Flow Studio Models."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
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


class Project(Base):
    """Project Entity (Sub-division of an Organization)."""

    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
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
    environments: Mapped[List["Environment"]] = relationship(
        "Environment", back_populates="project", cascade="all, delete-orphan"
    )


class Environment(Base):
    """Deployment Environment Entity (Production, Staging, DR)."""

    __tablename__ = "environments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    environment_type: Mapped[str] = mapped_column(
        String(50), default="PROD", nullable=False
    )
    region: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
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
    project: Mapped["Project"] = relationship("Project", back_populates="environments")
    business_flows: Mapped[List["BusinessFlow"]] = relationship(
        "BusinessFlow", back_populates="environment", cascade="all, delete-orphan"
    )
    services: Mapped[List["Service"]] = relationship(
        "Service", back_populates="environment", cascade="all, delete-orphan"
    )


class BusinessFlow(Base):
    """Business Flow Entity (Sequence of workflow steps and visual canvas layout)."""

    __tablename__ = "business_flows"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("environments.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sla_max_latency_ms: Mapped[int] = mapped_column(
        Integer, default=1000, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="DRAFT", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    graph_layout_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, default=dict, nullable=True
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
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

    # Relationships
    environment: Mapped["Environment"] = relationship(
        "Environment", back_populates="business_flows"
    )
    connections: Mapped[List["ServiceConnection"]] = relationship(
        "ServiceConnection", back_populates="business_flow", cascade="all, delete-orphan"
    )


class Service(Base):
    """Software Service / Endpoint Entity."""

    __tablename__ = "services"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("environments.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    service_type: Mapped[str] = mapped_column(
        String(100), default="MICROSERVICE", nullable=False
    )
    criticality: Mapped[str] = mapped_column(
        String(50), default="MEDIUM", nullable=False
    )
    health_status: Mapped[str] = mapped_column(
        String(50), default="UNKNOWN", nullable=False
    )
    endpoint_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    metadata_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, default=dict, nullable=True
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

    # Relationships
    environment: Mapped["Environment"] = relationship(
        "Environment", back_populates="services"
    )


class ServiceConnection(Base):
    """Service Connection Dependency Entity (Edge in Business Flow DAG)."""

    __tablename__ = "service_connections"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    business_flow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("business_flows.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("services.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("services.id", ondelete="CASCADE"),
        nullable=False,
    )
    connection_type: Mapped[str] = mapped_column(
        String(50), default="HTTP", nullable=False
    )
    max_latency_ms: Mapped[int] = mapped_column(
        Integer, default=500, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=current_utc_time, nullable=False
    )

    # Relationships
    business_flow: Mapped["BusinessFlow"] = relationship(
        "BusinessFlow", back_populates="connections"
    )
    source_service: Mapped["Service"] = relationship(
        "Service", foreign_keys=[source_service_id]
    )
    target_service: Mapped["Service"] = relationship(
        "Service", foreign_keys=[target_service_id]
    )
