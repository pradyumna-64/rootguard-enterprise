"""Topology Pydantic Response Schemas (Sprint F5.7)."""

from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class TopologyNodeResponse(BaseModel):
    """Pydantic model representing a topology service node."""

    id: str = Field(..., description="Unique node identifier")
    name: str = Field(..., description="Human-readable service name")
    type: str = Field("SERVICE", description="Node type: SERVICE, DATABASE, QUEUE, CACHE, GATEWAY")
    tier: int = Field(1, description="Topology tier depth level")
    environment: str = Field("production", description="Environment scope: production or staging")
    status: str = Field("HEALTHY", description="Service health status: HEALTHY, DEGRADED, CRITICAL")
    latency_ms: Optional[float] = Field(None, description="Average P50 latency in ms")
    p99_latency_ms: Optional[float] = Field(None, description="P99 latency in ms")
    sla_latency_target_ms: Optional[float] = Field(None, description="Target SLA latency in ms")
    error_rate: Optional[float] = Field(None, description="Error rate percentage (0.0 to 100.0)")
    rps: Optional[float] = Field(None, description="Requests per second throughput")
    upstream_ids: List[str] = Field(default_factory=list, description="Upstream caller service IDs")
    downstream_ids: List[str] = Field(default_factory=list, description="Downstream dependency service IDs")

    model_config = ConfigDict(from_attributes=True)


class TopologyEdgeResponse(BaseModel):
    """Pydantic model representing a dependency connection edge."""

    id: str = Field(..., description="Unique edge identifier")
    source: str = Field(..., description="Source service node ID")
    target: str = Field(..., description="Target service node ID")
    rps: Optional[float] = Field(None, description="Traffic throughput across link")
    error_rate: Optional[float] = Field(None, description="Link error rate percentage")
    latency_ms: Optional[float] = Field(None, description="Link latency in ms")
    status: str = Field("HEALTHY", description="Edge status: HEALTHY, DEGRADED, CRITICAL")

    model_config = ConfigDict(from_attributes=True)


class TopologyGraphResponse(BaseModel):
    """Pydantic response model for the complete topology map."""

    nodes: List[TopologyNodeResponse] = Field(default_factory=list)
    edges: List[TopologyEdgeResponse] = Field(default_factory=list)
    environment: Optional[str] = Field("production", description="Target environment filter")

    model_config = ConfigDict(from_attributes=True)
