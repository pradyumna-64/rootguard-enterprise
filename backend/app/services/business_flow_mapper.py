"""Business Flow Mapper Service & LRU Cache (Sprint 4.2.1)."""

import logging
import threading
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.project_management import BusinessFlow, Environment, Service
from app.models.telemetry import TelemetryEvent
from app.repositories.project_management import (
    BusinessFlowRepository,
    EnvironmentRepository,
    ServiceRepository,
)
from app.schemas.telemetry import BusinessFlowContext

logger = logging.getLogger(__name__)


class ServiceResolutionError(Exception):
    """Raised when a telemetry event cannot be mapped to a valid Service entity."""

    pass


class CompiledNode:
    """In-memory representation of a DAG node in graph_layout_json."""

    def __init__(
        self,
        node_id: str,
        node_name: str,
        service_id: Optional[UUID],
        criticality: str = "MEDIUM",
        sla_latency_ms: Optional[float] = None,
    ):
        self.node_id = node_id
        self.node_name = node_name
        self.service_id = service_id
        self.criticality = criticality
        self.sla_latency_ms = sla_latency_ms


class CompiledDAGGraph:
    """Compiled in-memory DAG graph topology for fast O(1) telemetry mapping."""

    def __init__(self, flow: BusinessFlow):
        self.flow_id: UUID = flow.id
        self.flow_name: str = flow.name
        self.version: int = getattr(flow, "version", 1)
        self.sla_max_latency_ms: float = float(getattr(flow, "sla_max_latency_ms", 1000.0))
        
        self.nodes_by_service_id: Dict[UUID, CompiledNode] = {}
        self.nodes_by_name: Dict[str, CompiledNode] = {}
        self.nodes_by_id: Dict[str, CompiledNode] = {}
        
        self.in_degrees: Dict[str, int] = {}
        self.upstream_adjacencies: Dict[str, List[str]] = {}
        self.downstream_adjacencies: Dict[str, List[str]] = {}

        self._compile(flow.graph_layout_json or {})

    def _compile(self, graph_json: Dict[str, Any]) -> None:
        nodes_raw = graph_json.get("nodes", [])
        edges_raw = graph_json.get("edges", [])

        for n in nodes_raw:
            nid = str(n.get("id", ""))
            nname = str(n.get("name", n.get("label", nid)))
            
            raw_svc_id = n.get("service_id")
            parsed_svc_id: Optional[UUID] = None
            if raw_svc_id:
                try:
                    parsed_svc_id = UUID(str(raw_svc_id))
                except (ValueError, TypeError):
                    parsed_svc_id = None

            criticality = n.get("criticality", n.get("data", {}).get("criticality", "MEDIUM"))
            sla = n.get("sla_latency_ms", n.get("data", {}).get("sla_latency_ms"))

            cnode = CompiledNode(
                node_id=nid,
                node_name=nname,
                service_id=parsed_svc_id,
                criticality=str(criticality).upper(),
                sla_latency_ms=float(sla) if sla is not None else None,
            )

            self.nodes_by_id[nid] = cnode
            if parsed_svc_id:
                self.nodes_by_service_id[parsed_svc_id] = cnode
            if nname:
                self.nodes_by_name[nname.lower()] = cnode

            self.in_degrees[nid] = 0
            self.upstream_adjacencies[nid] = []
            self.downstream_adjacencies[nid] = []

        for e in edges_raw:
            source = str(e.get("source", ""))
            target = str(e.get("target", ""))

            if source in self.nodes_by_id and target in self.nodes_by_id:
                self.in_degrees[target] = self.in_degrees.get(target, 0) + 1
                self.downstream_adjacencies[source].append(target)
                self.upstream_adjacencies[target].append(source)

    def find_node(self, service_id: UUID, service_name: str) -> Optional[CompiledNode]:
        """Match node by service_id primary key first, falling back to lowercased service_name."""
        if service_id in self.nodes_by_service_id:
            return self.nodes_by_service_id[service_id]
        return self.nodes_by_name.get(service_name.lower())


class BusinessFlowMapperCache:
    """Thread-safe in-memory LRU Cache for compiled Business Flow DAG topologies."""

    def __init__(self, max_size: int = 10000, ttl_seconds: float = 60.0):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self._cache: OrderedDict[Tuple[UUID, UUID], Tuple[float, Any]] = OrderedDict()
        self._lock = threading.RLock()

    def get(self, env_id: UUID, service_id: UUID) -> Optional[Any]:
        with self._lock:
            key = (env_id, service_id)
            if key not in self._cache:
                return None
            created_time, payload = self._cache[key]
            if time.time() - created_time > self.ttl_seconds:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return payload

    def put(self, env_id: UUID, service_id: UUID, payload: Any) -> None:
        with self._lock:
            key = (env_id, service_id)
            if key in self._cache:
                self._cache.move_to_end(key)
            self._cache[key] = (time.time(), payload)
            if len(self._cache) > self.max_size:
                self._cache.popitem(last=False)

    def invalidate(self, env_id: UUID) -> None:
        with self._lock:
            keys_to_del = [k for k in self._cache.keys() if k[0] == env_id]
            for k in keys_to_del:
                del self._cache[k]

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()


# Global singleton cache instance
mapper_cache = BusinessFlowMapperCache()


class BusinessFlowMapperService:
    """Single-responsibility service for resolving Business Flow context from telemetry."""

    def __init__(
        self,
        cache: Optional[BusinessFlowMapperCache] = None,
    ):
        self.cache = cache or mapper_cache

    def map_event(self, db: Session, event: TelemetryEvent) -> BusinessFlowContext:
        """Map a canonical TelemetryEvent to its BusinessFlowContext DTO."""
        if not event.service_id:
            raise ServiceResolutionError("Telemetry event missing mandatory 'service_id' mapping.")

        service_repo = ServiceRepository(db)
        env_repo = EnvironmentRepository(db)
        flow_repo = BusinessFlowRepository(db)

        # 1. Resolve Service
        svc: Optional[Service] = service_repo.get_by_id(event.service_id)
        if not svc:
            raise ServiceResolutionError(
                f"Service '{event.service_id}' not found in database."
            )

        # 2. Resolve Environment
        env: Optional[Environment] = env_repo.get_by_id(svc.environment_id)
        env_name = env.name if env else "Unknown Environment"
        env_type = getattr(env, "environment_type", "PROD") if env else "PROD"

        # 3. Check LRU Cache
        cache_hit = self.cache.get(svc.environment_id, svc.id)
        if cache_hit:
            return self._build_context_from_cached(event, svc, env_name, env_type, cache_hit)

        # 4. Cache Miss - Query Active Business Flows for Environment
        flows: List[BusinessFlow] = flow_repo.list_by_environment(svc.environment_id)
        active_flows = [f for f in flows if getattr(f, "is_active", True)]

        if not active_flows:
            # Fallback: Environment has no active Business Flows registered
            return BusinessFlowContext(
                event_id=event.id,
                organization_id=event.organization_id,
                source_id=event.source_id,
                environment_id=svc.environment_id,
                environment_name=env_name,
                environment_type=env_type,
                service_id=svc.id,
                service_name=svc.name,
                service_type=svc.service_type,
                business_flow_id=uuid.UUID("00000000-0000-0000-0000-000000000000"),
                business_flow_name="Unmapped Business Flow",
                business_flow_version=1,
                flow_sla_max_latency_ms=1000.0,
                associated_flow_ids=[],
                associated_flow_names=[],
                node_id=f"node-{svc.name.lower().replace(' ', '-')}",
                node_name=svc.name,
                node_criticality=svc.criticality,
                is_entry_point=False,
                node_sla_latency_ms=None,
                upstream_node_ids=[],
                downstream_node_ids=[],
                mapping_status="UNMAPPED_BUSINESS_FLOW",
                mapped_at=datetime.now(timezone.utc),
            )

        # 5. Compile DAG Graphs and Find Node Matches
        matched_results: List[Tuple[CompiledDAGGraph, CompiledNode]] = []
        for flow in active_flows:
            compiled_graph = CompiledDAGGraph(flow)
            cnode = compiled_graph.find_node(svc.id, svc.name)
            if cnode:
                matched_results.append((compiled_graph, cnode))

        if not matched_results:
            # Service exists in DB but is not placed on any canvas DAG layout
            return BusinessFlowContext(
                event_id=event.id,
                organization_id=event.organization_id,
                source_id=event.source_id,
                environment_id=svc.environment_id,
                environment_name=env_name,
                environment_type=env_type,
                service_id=svc.id,
                service_name=svc.name,
                service_type=svc.service_type,
                business_flow_id=active_flows[0].id,
                business_flow_name=active_flows[0].name,
                business_flow_version=getattr(active_flows[0], "version", 1),
                flow_sla_max_latency_ms=float(getattr(active_flows[0], "sla_max_latency_ms", 1000.0)),
                associated_flow_ids=[f.id for f in active_flows],
                associated_flow_names=[f.name for f in active_flows],
                node_id=f"node-{svc.name.lower().replace(' ', '-')}",
                node_name=svc.name,
                node_criticality=svc.criticality,
                is_entry_point=False,
                node_sla_latency_ms=None,
                upstream_node_ids=[],
                downstream_node_ids=[],
                mapping_status="UNMAPPED_DAG_NODE",
                mapped_at=datetime.now(timezone.utc),
            )

        # Primary flow is the first matched flow
        primary_graph, primary_node = matched_results[0]
        
        associated_ids = [graph.flow_id for graph, _ in matched_results]
        associated_names = [graph.flow_name for graph, _ in matched_results]

        in_degree = primary_graph.in_degrees.get(primary_node.node_id, 0)
        is_entry_point = (in_degree == 0)
        upstream_ids = primary_graph.upstream_adjacencies.get(primary_node.node_id, [])
        downstream_ids = primary_graph.downstream_adjacencies.get(primary_node.node_id, [])

        cache_payload = {
            "business_flow_id": primary_graph.flow_id,
            "business_flow_name": primary_graph.flow_name,
            "business_flow_version": primary_graph.version,
            "flow_sla_max_latency_ms": primary_graph.sla_max_latency_ms,
            "associated_flow_ids": associated_ids,
            "associated_flow_names": associated_names,
            "node_id": primary_node.node_id,
            "node_name": primary_node.node_name,
            "node_criticality": primary_node.criticality or svc.criticality,
            "is_entry_point": is_entry_point,
            "node_sla_latency_ms": primary_node.sla_latency_ms,
            "upstream_node_ids": upstream_ids,
            "downstream_node_ids": downstream_ids,
            "mapping_status": "FULLY_MAPPED",
        }

        # Store in LRU cache
        self.cache.put(svc.environment_id, svc.id, cache_payload)

        return self._build_context_from_cached(event, svc, env_name, env_type, cache_payload)

    def _build_context_from_cached(
        self,
        event: TelemetryEvent,
        svc: Service,
        env_name: str,
        env_type: str,
        cached: Dict[str, Any],
    ) -> BusinessFlowContext:
        return BusinessFlowContext(
            event_id=event.id,
            organization_id=event.organization_id,
            source_id=event.source_id,
            environment_id=svc.environment_id,
            environment_name=env_name,
            environment_type=env_type,
            service_id=svc.id,
            service_name=svc.name,
            service_type=svc.service_type,
            business_flow_id=cached["business_flow_id"],
            business_flow_name=cached["business_flow_name"],
            business_flow_version=cached["business_flow_version"],
            flow_sla_max_latency_ms=cached["flow_sla_max_latency_ms"],
            associated_flow_ids=cached["associated_flow_ids"],
            associated_flow_names=cached["associated_flow_names"],
            node_id=cached["node_id"],
            node_name=cached["node_name"],
            node_criticality=cached["node_criticality"],
            is_entry_point=cached["is_entry_point"],
            node_sla_latency_ms=cached["node_sla_latency_ms"],
            upstream_node_ids=cached["upstream_node_ids"],
            downstream_node_ids=cached["downstream_node_ids"],
            mapping_status=cached["mapping_status"],
            mapped_at=datetime.now(timezone.utc),
        )

    def invalidate_cache(self, environment_id: UUID) -> None:
        """Purge stale LRU cache entries for an environment."""
        self.cache.invalidate(environment_id)
