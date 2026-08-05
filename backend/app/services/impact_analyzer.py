"""Impact Analyzer Service for Sprint 4.2.3.

Evaluates topological dependency impact, BFS blast radius traversal with cycle detection,
entry point customer journey disruption, criticality propagation attenuation, and emits ImpactContext DTO.
"""

import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.repositories.project_management import BusinessFlowRepository
from app.schemas.telemetry import (
    BlastRadiusScope,
    BusinessFlowContext,
    ImpactContext,
    ImpactSeverity,
    ImpactTrend,
    ServiceHealthContext,
    ServiceHealthStatus,
    TraversalDetails,
    TraversalStep,
)
from app.services.business_flow_mapper import BusinessFlowMapperService, CompiledDAGGraph


class ImpactAnalyzerService:
    """Core Impact Analyzer Service for topological blast radius & cascade evaluation."""

    ATTENUATION_FACTOR: float = 0.85  # Configurable attenuation base gamma

    def __init__(self):
        self.mapper_service = BusinessFlowMapperService()

    def analyze_impact(
        self,
        db: Session,
        flow_context: BusinessFlowContext,
        health_context: ServiceHealthContext,
    ) -> Tuple[ImpactContext, TraversalDetails]:
        """Perform topological impact analysis and emit ImpactContext + TraversalDetails."""

        now_dt = datetime.now(timezone.utc)
        eval_id = uuid.uuid4()

        # If service is HEALTHY, return zero impact context immediately
        if health_context.health_status == ServiceHealthStatus.HEALTHY.value or health_context.health_score >= 85.0:
            return self._build_healthy_impact_context(eval_id, flow_context, health_context, now_dt)

        # Retrieve compiled DAG for topology traversal
        compiled_dag = self._get_compiled_dag(db, flow_context.business_flow_id)

        # 1. Downstream BFS Traversal (Cascade Detection) & Cycle Protection
        downstream_nodes, max_depth, traversal_steps = self._traverse_downstream(
            compiled_dag, flow_context.node_id, flow_context.downstream_node_ids
        )

        # Extract downstream service IDs & names
        downstream_svc_ids = []
        downstream_svc_names = []
        for n_id in downstream_nodes:
            if compiled_dag and hasattr(compiled_dag, "nodes_by_id"):
                node_data = compiled_dag.nodes_by_id.get(n_id, {})
                svc_id_str = node_data.get("service_id") if isinstance(node_data, dict) else getattr(node_data, "service_id", None)
                svc_name = node_data.get("label", n_id) if isinstance(node_data, dict) else getattr(node_data, "node_name", n_id)
            else:
                svc_id_str = None
                svc_name = n_id

            if svc_id_str:
                try:
                    s_id = UUID(str(svc_id_str))
                    if s_id != flow_context.service_id and s_id not in downstream_svc_ids:
                        downstream_svc_ids.append(s_id)
                        downstream_svc_names.append(svc_name)
                except ValueError:
                    pass
            elif n_id not in downstream_svc_names:
                downstream_svc_names.append(svc_name)


        # 2. Upstream BFS Traversal (Entry Point Customer Journey Trace)
        entry_impacted, entry_point_nodes, upstream_svc_ids, upstream_steps = self._traverse_upstream(
            compiled_dag, flow_context.node_id, flow_context.upstream_node_ids
        )
        traversal_steps.extend(upstream_steps)

        # 3. Multi-Flow Association Resolution
        affected_flow_ids = list(flow_context.associated_flow_ids)
        affected_flow_names = list(flow_context.associated_flow_names)
        if flow_context.business_flow_id not in affected_flow_ids:
            affected_flow_ids.append(flow_context.business_flow_id)
            affected_flow_names.append(flow_context.business_flow_name)

        is_multi_flow = len(affected_flow_ids) > 1

        # 4. Attenuated Propagation Factor
        propagation_factor = round(math_pow(self.ATTENUATION_FACTOR, max_depth), 4)

        # 5. Blast Radius Score Calculation
        blast_score, blast_scope = self._calculate_blast_radius(
            health_score=health_context.health_score,
            criticality=flow_context.node_criticality,
            downstream_count=len(downstream_nodes),
            is_multi_flow=is_multi_flow,
            entry_impacted=entry_impacted,
        )

        # 6. Impact Severity Classification
        severity = self._classify_impact_severity(blast_score, entry_impacted)

        impact_ctx = ImpactContext(
            evaluation_id=eval_id,
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            health_status=health_context.health_status,
            health_score=health_context.health_score,
            sla_status=health_context.sla_status,
            impact_severity=severity,
            blast_radius_scope=blast_scope,
            blast_radius_score=round(blast_score, 2),
            entry_point_impacted=entry_impacted,
            impacted_entry_point_nodes=entry_point_nodes,
            impacted_downstream_service_ids=downstream_svc_ids,
            impacted_downstream_service_names=downstream_svc_names,
            impacted_upstream_service_ids=upstream_svc_ids,
            affected_flow_ids=affected_flow_ids,
            affected_flow_names=affected_flow_names,
            max_downstream_depth=max_depth,
            propagation_factor=propagation_factor,
            impact_trend=ImpactTrend.STABLE,
            cascade_velocity_rpm=0.0,
            analyzed_at=now_dt,
        )

        details = TraversalDetails(
            visited_nodes_count=len(set(s.node_id for s in traversal_steps)),
            traversal_depth=max_depth,
            traversal_path=traversal_steps,
        )

        return impact_ctx, details

    def _get_compiled_dag(self, db: Session, flow_id: Optional[UUID]) -> Optional[CompiledDAGGraph]:
        if not flow_id or flow_id == UUID("00000000-0000-0000-0000-000000000000"):
            return None
        flow_repo = BusinessFlowRepository(db)
        flow = flow_repo.get_by_id(flow_id)
        if not flow:
            return None
        return CompiledDAGGraph(flow)

    def _traverse_downstream(
        self, compiled_dag: Optional[CompiledDAGGraph], source_node_id: str, fallback_downstream: List[str] = None
    ) -> Tuple[List[str], int, List[TraversalStep]]:
        """Perform BFS downstream queue traversal with cycle detection."""
        visited: Set[str] = {source_node_id}
        queue = deque([(source_node_id, 0)])
        downstream_nodes: List[str] = []
        steps: List[TraversalStep] = [
            TraversalStep(node_id=source_node_id, depth=0, step_type="SOURCE")
        ]
        max_depth = 0

        while queue:
            curr_id, depth = queue.popleft()
            max_depth = max(max_depth, depth)

            children = []
            if compiled_dag and hasattr(compiled_dag, "downstream_adjacencies"):
                children = compiled_dag.downstream_adjacencies.get(curr_id, [])
            elif curr_id == source_node_id and fallback_downstream:
                children = fallback_downstream

            for child_id in children:
                if child_id not in visited:
                    visited.add(child_id)
                    downstream_nodes.append(child_id)
                    queue.append((child_id, depth + 1))

                    node_data = compiled_dag.nodes_by_id.get(child_id, {}) if compiled_dag and hasattr(compiled_dag, "nodes_by_id") else {}
                    svc_id_str = node_data.get("service_id") if isinstance(node_data, dict) else getattr(node_data, "service_id", None)
                    svc_id = UUID(str(svc_id_str)) if svc_id_str else None
                    svc_name = node_data.get("label", child_id) if isinstance(node_data, dict) else getattr(node_data, "node_name", child_id)
                    steps.append(
                        TraversalStep(
                            node_id=child_id,
                            depth=depth + 1,
                            step_type="DOWNSTREAM",
                            service_id=svc_id,
                            service_name=svc_name,
                        )
                    )

        return downstream_nodes, max_depth, steps

    def _traverse_upstream(
        self, compiled_dag: Optional[CompiledDAGGraph], source_node_id: str, fallback_upstream: List[str] = None
    ) -> Tuple[bool, List[str], List[UUID], List[TraversalStep]]:
        """Perform BFS upstream queue traversal to trace customer entry points."""
        visited: Set[str] = {source_node_id}
        queue = deque([(source_node_id, 0)])
        entry_nodes: List[str] = []
        upstream_svc_ids: List[UUID] = []
        steps: List[TraversalStep] = []
        entry_impacted = False

        if compiled_dag and hasattr(compiled_dag, "nodes_by_id"):
            source_data = compiled_dag.nodes_by_id.get(source_node_id, {})
            is_source_ep = False
            if isinstance(source_data, dict):
                is_source_ep = source_data.get("is_entry_point") or compiled_dag.in_degrees.get(source_node_id, 0) == 0
            else:
                is_source_ep = getattr(source_data, "is_entry_point", False) or compiled_dag.in_degrees.get(source_node_id, 0) == 0
            if is_source_ep:
                entry_impacted = True
                entry_nodes.append(source_node_id)

        while queue:
            curr_id, depth = queue.popleft()

            parents = []
            if compiled_dag and hasattr(compiled_dag, "upstream_adjacencies"):
                parents = compiled_dag.upstream_adjacencies.get(curr_id, [])
            elif curr_id == source_node_id and fallback_upstream:
                parents = fallback_upstream

            for parent_id in parents:
                if parent_id not in visited:
                    visited.add(parent_id)
                    queue.append((parent_id, depth + 1))

                    parent_data = compiled_dag.nodes_by_id.get(parent_id, {}) if compiled_dag and hasattr(compiled_dag, "nodes_by_id") else {}
                    svc_id_str = parent_data.get("service_id") if isinstance(parent_data, dict) else getattr(parent_data, "service_id", None)
                    if svc_id_str:
                        try:
                            s_id = UUID(str(svc_id_str))
                            if s_id not in upstream_svc_ids:
                                upstream_svc_ids.append(s_id)
                        except ValueError:
                            pass

                    is_ep = False
                    if compiled_dag:
                        if isinstance(parent_data, dict):
                            is_ep = parent_data.get("is_entry_point") or compiled_dag.in_degrees.get(parent_id, 0) == 0
                        else:
                            is_ep = getattr(parent_data, "is_entry_point", False) or compiled_dag.in_degrees.get(parent_id, 0) == 0
                    if is_ep:
                        entry_impacted = True
                        if parent_id not in entry_nodes:
                            entry_nodes.append(parent_id)
                        steps.append(
                            TraversalStep(
                                node_id=parent_id,
                                depth=depth + 1,
                                step_type="UPSTREAM_ENTRY_POINT",
                                service_name=parent_data.get("label", parent_id) if isinstance(parent_data, dict) else getattr(parent_data, "node_name", parent_id),
                            )
                        )

        return entry_impacted, entry_nodes, upstream_svc_ids, steps


    def _calculate_blast_radius(
        self,
        health_score: float,
        criticality: str,
        downstream_count: int,
        is_multi_flow: bool,
        entry_impacted: bool,
    ) -> Tuple[float, BlastRadiusScope]:
        crit_weight = self._get_criticality_weight(criticality)
        multi_factor = 1.5 if is_multi_flow else 1.0

        raw_blast = (100.0 - health_score) * crit_weight * (1.0 + 0.25 * downstream_count) * multi_factor
        blast_score = max(0.0, min(100.0, raw_blast))

        if entry_impacted:
            scope = BlastRadiusScope.SYSTEM_WIDE
        elif is_multi_flow:
            scope = BlastRadiusScope.MULTI_FLOW
        elif downstream_count > 0:
            scope = BlastRadiusScope.FLOW_LEVEL
        else:
            scope = BlastRadiusScope.LOCALIZED

        return blast_score, scope

    def _classify_impact_severity(self, blast_score: float, entry_impacted: bool) -> ImpactSeverity:
        if blast_score == 0.0:
            return ImpactSeverity.NONE
        elif blast_score > 80.0 or (entry_impacted and blast_score > 50.0):
            return ImpactSeverity.CRITICAL
        elif blast_score > 55.0 or entry_impacted:
            return ImpactSeverity.HIGH
        elif blast_score > 25.0:
            return ImpactSeverity.MEDIUM
        return ImpactSeverity.LOW

    def _get_criticality_weight(self, criticality: str) -> float:
        crit = (criticality or "MEDIUM").upper()
        if crit == "MISSION_CRITICAL":
            return 1.25
        elif crit == "HIGH":
            return 1.0
        elif crit == "MEDIUM":
            return 0.85
        elif crit == "LOW":
            return 0.7
        return 1.0

    def _build_healthy_impact_context(
        self,
        eval_id: UUID,
        flow_context: BusinessFlowContext,
        health_context: ServiceHealthContext,
        evaluated_at: datetime,
    ) -> Tuple[ImpactContext, TraversalDetails]:
        ctx = ImpactContext(
            evaluation_id=eval_id,
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            health_status=health_context.health_status,
            health_score=health_context.health_score,
            sla_status=health_context.sla_status,
            impact_severity=ImpactSeverity.NONE,
            blast_radius_scope=BlastRadiusScope.LOCALIZED,
            blast_radius_score=0.0,
            entry_point_impacted=False,
            impacted_entry_point_nodes=[],
            impacted_downstream_service_ids=[],
            impacted_downstream_service_names=[],
            impacted_upstream_service_ids=[],
            affected_flow_ids=list(flow_context.associated_flow_ids),
            affected_flow_names=list(flow_context.associated_flow_names),
            max_downstream_depth=0,
            propagation_factor=1.0,
            impact_trend=ImpactTrend.STABLE,
            cascade_velocity_rpm=0.0,
            analyzed_at=evaluated_at,
        )
        details = TraversalDetails(
            visited_nodes_count=1,
            traversal_depth=0,
            traversal_path=[TraversalStep(node_id=flow_context.node_id, depth=0, step_type="SOURCE")],
        )
        return ctx, details


def math_pow(base: float, exp: int) -> float:
    return float(base ** exp)
