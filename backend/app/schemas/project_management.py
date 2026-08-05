"""Pydantic v2 Schemas for Project Management & Business Flow Studio."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


# --- Project Schemas ---
class ProjectBase(BaseModel):
    name: str
    description: Optional[str] = None


class ProjectCreate(ProjectBase):
    organization_id: UUID


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class ProjectOut(ProjectBase):
    id: UUID
    organization_id: UUID
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Environment Schemas ---
class EnvironmentBase(BaseModel):
    name: str
    environment_type: str = "PROD"
    region: Optional[str] = "us-east-1"


class EnvironmentCreate(EnvironmentBase):
    project_id: UUID


class EnvironmentUpdate(BaseModel):
    name: Optional[str] = None
    environment_type: Optional[str] = None
    region: Optional[str] = None


class EnvironmentOut(EnvironmentBase):
    id: UUID
    project_id: UUID
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Service Schemas ---
class ServiceBase(BaseModel):
    name: str
    service_type: str = "MICROSERVICE"
    criticality: str = "MEDIUM"
    health_status: str = "UNKNOWN"
    endpoint_url: Optional[str] = None
    metadata_json: Optional[Dict[str, Any]] = None


class ServiceCreate(ServiceBase):
    environment_id: UUID


class ServiceOut(ServiceBase):
    id: UUID
    environment_id: UUID
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Service Connection Schemas ---
class ServiceConnectionBase(BaseModel):
    source_service_id: UUID
    target_service_id: UUID
    connection_type: str = "HTTP"
    max_latency_ms: int = 500


class ServiceConnectionCreate(ServiceConnectionBase):
    business_flow_id: UUID


class ServiceConnectionOut(ServiceConnectionBase):
    id: UUID
    business_flow_id: UUID
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Business Flow Schemas (with React Flow Graph Payload) ---
class BusinessFlowBase(BaseModel):
    name: str
    description: Optional[str] = None
    sla_max_latency_ms: int = 1000
    version: int = 1
    status: str = "DRAFT"


class BusinessFlowCreate(BusinessFlowBase):
    environment_id: UUID
    graph_layout_json: Optional[Dict[str, Any]] = None
    template_type: Optional[str] = "BLANK"


class BusinessFlowUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    sla_max_latency_ms: Optional[int] = None
    version: Optional[int] = None
    status: Optional[str] = None
    is_active: Optional[bool] = None
    graph_layout_json: Optional[Dict[str, Any]] = None


class BusinessFlowOut(BusinessFlowBase):
    id: UUID
    environment_id: UUID
    is_active: bool
    graph_layout_json: Optional[Dict[str, Any]] = None
    created_by: Optional[UUID] = None
    updated_by: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)
