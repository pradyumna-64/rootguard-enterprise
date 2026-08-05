"""Unit and Integration Tests for Business Flow Mapper (Sprint 4.2.1)."""

import uuid
from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.project_management import BusinessFlow, Environment, Project, Service
from app.models.telemetry import TelemetryEvent
from app.services.business_flow_mapper import (
    BusinessFlowMapperService,
    ServiceResolutionError,
    mapper_cache,
)


def test_business_flow_mapper_service_direct(db_session: Session) -> None:
    # Clear LRU cache before test
    mapper_cache.clear()

    # 1. Setup Test Environment, Services, and DAG Flow
    proj_id = uuid.uuid4()
    org_id = uuid.uuid4()

    env = Environment(
        id=uuid.uuid4(),
        project_id=proj_id,
        name="Production",
        environment_type="PROD",
    )
    db_session.add(env)

    gw_svc = Service(
        id=uuid.uuid4(),
        environment_id=env.id,
        name="API Gateway",
        service_type="API_GATEWAY",
        criticality="HIGH",
    )
    chk_svc = Service(
        id=uuid.uuid4(),
        environment_id=env.id,
        name="Checkout Service",
        service_type="MICROSERVICE",
        criticality="MISSION_CRITICAL",
    )
    pay_svc = Service(
        id=uuid.uuid4(),
        environment_id=env.id,
        name="Payment Service",
        service_type="MICROSERVICE",
        criticality="HIGH",
    )
    db_session.add_all([gw_svc, chk_svc, pay_svc])

    graph_layout = {
        "nodes": [
            {
                "id": "node-gateway",
                "name": "API Gateway",
                "service_id": str(gw_svc.id),
                "criticality": "HIGH",
            },
            {
                "id": "node-checkout",
                "name": "Checkout Service",
                "service_id": str(chk_svc.id),
                "criticality": "MISSION_CRITICAL",
            },
            {
                "id": "node-payment",
                "name": "Payment Service",
                "service_id": str(pay_svc.id),
                "criticality": "HIGH",
            },
        ],
        "edges": [
            {"source": "node-gateway", "target": "node-checkout"},
            {"source": "node-checkout", "target": "node-payment"},
        ],
    }

    flow = BusinessFlow(
        id=uuid.uuid4(),
        environment_id=env.id,
        name="E-Commerce Checkout Flow",
        version=2,
        sla_max_latency_ms=800,
        is_active=True,
        graph_layout_json=graph_layout,
    )
    db_session.add(flow)
    db_session.commit()

    mapper = BusinessFlowMapperService()

    # 2. Test Entry Point Node (API Gateway)
    gw_event = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=uuid.uuid4(),
        service_id=gw_svc.id,
        event_type="METRIC",
        metric_name="http_requests",
        latency_ms=25.0,
        timestamp=datetime.now(timezone.utc),
    )

    gw_context = mapper.map_event(db_session, gw_event)
    assert gw_context.service_name == "API Gateway"
    assert gw_context.business_flow_name == "E-Commerce Checkout Flow"
    assert gw_context.business_flow_version == 2
    assert gw_context.node_id == "node-gateway"
    assert gw_context.is_entry_point is True
    assert gw_context.upstream_node_ids == []
    assert gw_context.downstream_node_ids == ["node-checkout"]
    assert gw_context.mapping_status == "FULLY_MAPPED"

    # 3. Test Downstream Microservice Node (Checkout Service)
    chk_event = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=uuid.uuid4(),
        service_id=chk_svc.id,
        event_type="METRIC",
        metric_name="http_request_duration_ms",
        latency_ms=180.0,
        timestamp=datetime.now(timezone.utc),
    )

    chk_context = mapper.map_event(db_session, chk_event)
    assert chk_context.service_name == "Checkout Service"
    assert chk_context.node_id == "node-checkout"
    assert chk_context.is_entry_point is False
    assert chk_context.upstream_node_ids == ["node-gateway"]
    assert chk_context.downstream_node_ids == ["node-payment"]
    assert chk_context.node_criticality == "MISSION_CRITICAL"

    # 4. Test LRU Cache Invalidation
    mapper.invalidate_cache(env.id)
    cached_payload = mapper_cache.get(env.id, chk_svc.id)
    assert cached_payload is None

    # Re-map triggers cache population
    chk_context_2 = mapper.map_event(db_session, chk_event)
    assert chk_context_2.service_name == "Checkout Service"
    assert mapper_cache.get(env.id, chk_svc.id) is not None


def test_business_flow_mapper_missing_service(db_session: Session) -> None:
    mapper = BusinessFlowMapperService()
    invalid_event = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        source_id=uuid.uuid4(),
        service_id=uuid.uuid4(),  # Random non-existent service ID
        event_type="METRIC",
        timestamp=datetime.now(timezone.utc),
    )

    with pytest.raises(ServiceResolutionError) as exc_info:
        mapper.map_event(db_session, invalid_event)

    assert "not found in database" in str(exc_info.value)


def test_business_flow_mapper_multi_flow_association(db_session: Session) -> None:
    mapper_cache.clear()

    env_id = uuid.uuid4()
    env = Environment(id=env_id, project_id=uuid.uuid4(), name="Staging", environment_type="STAGING")
    db_session.add(env)

    pay_svc = Service(id=uuid.uuid4(), environment_id=env_id, name="Shared Payment Service", criticality="HIGH")
    db_session.add(pay_svc)

    flow1 = BusinessFlow(
        id=uuid.uuid4(),
        environment_id=env_id,
        name="Checkout Flow",
        is_active=True,
        graph_layout_json={
            "nodes": [{"id": "node-pay-1", "name": "Shared Payment Service", "service_id": str(pay_svc.id)}],
            "edges": [],
        },
    )
    flow2 = BusinessFlow(
        id=uuid.uuid4(),
        environment_id=env_id,
        name="Subscription Renewal Flow",
        is_active=True,
        graph_layout_json={
            "nodes": [{"id": "node-pay-2", "name": "Shared Payment Service", "service_id": str(pay_svc.id)}],
            "edges": [],
        },
    )
    db_session.add_all([flow1, flow2])
    db_session.commit()

    event = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        source_id=uuid.uuid4(),
        service_id=pay_svc.id,
        event_type="METRIC",
        timestamp=datetime.now(timezone.utc),
    )

    mapper = BusinessFlowMapperService()
    ctx = mapper.map_event(db_session, event)

    assert len(ctx.associated_flow_ids) == 2
    assert "Checkout Flow" in ctx.associated_flow_names
    assert "Subscription Renewal Flow" in ctx.associated_flow_names


def test_business_flow_mapper_verification_endpoint(client: TestClient) -> None:
    # 1. Auth Setup
    client.post(
        "/api/v1/auth/register",
        json={"email": "mapper_test@rootguard.enterprise", "password": "Password123!", "full_name": "Mapper Tester"},
    )
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "mapper_test@rootguard.enterprise", "password": "Password123!"},
    )
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Workspace & Environment & Service Setup
    org_res = client.post("/api/v1/organizations", json={"name": "Mapper Test Org"}, headers=headers)
    org_id = org_res.json()["id"]

    proj_res = client.post("/api/v1/projects", json={"organization_id": org_id, "name": "Mapper Proj"}, headers=headers)
    proj_id = proj_res.json()["id"]

    envs_res = client.get(f"/api/v1/environments?project_id={proj_id}", headers=headers)
    env_id = envs_res.json()[0]["id"]

    svc_res = client.post(
        "/api/v1/services",
        json={"environment_id": env_id, "name": "Inventory Service", "service_type": "MICROSERVICE"},
        headers=headers,
    )
    svc_id = svc_res.json()["id"]

    client.post(
        "/api/v1/business-flows",
        json={"environment_id": env_id, "name": "Inventory Flow", "template_type": "SHOPFLOW"},
        headers=headers,
    )

    # 3. Call Mapper Verification API Endpoint
    verify_res = client.post(
        "/api/v1/telemetry/mapper/verify",
        json={
            "service_id": svc_id,
            "event_type": "METRIC",
            "metric_name": "http_request_duration_ms",
            "latency_ms": 120.0,
        },
        headers=headers,
    )

    assert verify_res.status_code == 200
    res_data = verify_res.json()
    assert res_data["success"] is True
    context = res_data["mapped_context"]
    assert context["service_name"] == "Inventory Service"
    assert context["environment_id"] == env_id
    assert context["mapping_status"] == "FULLY_MAPPED"
