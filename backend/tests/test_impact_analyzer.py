"""Unit & Integration Tests for Impact Analyzer (Sprint 4.2.3)."""

import uuid
from datetime import datetime, timezone
import pytest
from sqlalchemy.orm import Session

from app.schemas.telemetry import (
    BlastRadiusScope,
    BusinessFlowContext,
    ImpactSeverity,
    ServiceHealthContext,
    ServiceHealthStatus,
    SLABudgetStatus,
)
from app.services.business_flow_mapper import CompiledDAGGraph
from app.services.impact_analyzer import ImpactAnalyzerService
from app.services.service_health_engine import ServiceHealthEngineService


@pytest.fixture(autouse=True)
def reset_accumulators():
    ServiceHealthEngineService.clear_accumulators()
    yield
    ServiceHealthEngineService.clear_accumulators()


@pytest.fixture
def sample_contexts():
    svc_id = uuid.uuid4()
    flow_id = uuid.uuid4()

    flow_ctx = BusinessFlowContext(
        event_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        source_id=uuid.uuid4(),
        environment_id=uuid.uuid4(),
        environment_name="Development",
        environment_type="DEV",
        service_id=svc_id,
        service_name="Checkout Service",
        service_type="MICROSERVICE",
        business_flow_id=flow_id,
        business_flow_name="Order Flow",
        business_flow_version=1,
        flow_sla_max_latency_ms=1000.0,
        associated_flow_ids=[flow_id],
        associated_flow_names=["Order Flow"],
        node_id="node-checkout",
        node_name="Checkout Service",
        node_criticality="HIGH",
        is_entry_point=False,
        node_sla_latency_ms=200.0,
        upstream_node_ids=["node-customer"],
        downstream_node_ids=["node-payment"],
        mapping_status="FULLY_MAPPED",
        mapped_at=datetime.now(timezone.utc),
    )

    health_ctx = ServiceHealthContext(
        service_id=svc_id,
        service_name="Checkout Service",
        environment_id=flow_ctx.environment_id,
        business_flow_id=flow_id,
        business_flow_name="Order Flow",
        health_status=ServiceHealthStatus.HEALTHY,
        health_score=100.0,
        raw_health_score=100.0,
        sla_status=SLABudgetStatus.COMPLIANT,
        latency_current_ms=100.0,
        latency_p95_ms=100.0,
        error_rate_pct=0.0,
        throughput_rpm=10.0,
        active_violations=[],
        node_criticality="HIGH",
        evaluated_at=datetime.now(timezone.utc),
    )

    return flow_ctx, health_ctx


def test_healthy_service_impact(db_session: Session, sample_contexts):
    flow_ctx, health_ctx = sample_contexts
    analyzer = ImpactAnalyzerService()

    impact_ctx, details = analyzer.analyze_impact(db_session, flow_ctx, health_ctx)

    assert impact_ctx.impact_severity == ImpactSeverity.NONE
    assert impact_ctx.blast_radius_score == 0.0
    assert impact_ctx.blast_radius_scope == BlastRadiusScope.LOCALIZED
    assert impact_ctx.entry_point_impacted is False


def test_critical_service_impact_traversal(db_session: Session, sample_contexts):
    flow_ctx, health_ctx = sample_contexts
    health_ctx.health_status = ServiceHealthStatus.CRITICAL.value
    health_ctx.health_score = 20.0
    health_ctx.sla_status = SLABudgetStatus.VIOLATED.value

    analyzer = ImpactAnalyzerService()
    impact_ctx, details = analyzer.analyze_impact(db_session, flow_ctx, health_ctx)

    assert impact_ctx.impact_severity in [ImpactSeverity.HIGH, ImpactSeverity.CRITICAL]
    assert impact_ctx.blast_radius_score > 50.0
    assert details.visited_nodes_count > 0


def test_cycle_detection_in_downstream_traversal():
    from unittest.mock import MagicMock
    analyzer = ImpactAnalyzerService()
    mock_dag = MagicMock()
    mock_dag.nodes_by_id = {"node-A": {"label": "A"}, "node-B": {"label": "B"}}
    mock_dag.in_degrees = {"node-A": 1, "node-B": 1}
    mock_dag.upstream_adjacencies = {"node-A": ["node-B"], "node-B": ["node-A"]}
    mock_dag.downstream_adjacencies = {"node-A": ["node-B"], "node-B": ["node-A"]}

    nodes, max_depth, steps = analyzer._traverse_downstream(mock_dag, "node-A")

    # Visited set prevents infinite recursion
    assert len(nodes) == 1
    assert nodes[0] == "node-B"
    assert max_depth == 1

