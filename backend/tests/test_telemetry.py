"""Unit and Integration Tests for Telemetry Foundation APIs & Validator."""

from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient


def test_telemetry_foundation_flow(client: TestClient) -> None:
    # 1. Register & Login User
    reg_res = client.post(
        "/api/v1/auth/register",
        json={"email": "telemetry_user@rootguard.enterprise", "password": "Password123!", "full_name": "Telemetry Lead"},
    )
    assert reg_res.status_code == 201

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "telemetry_user@rootguard.enterprise", "password": "Password123!"},
    )
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Create Workspace
    org_res = client.post("/api/v1/organizations", json={"name": "Telemetry Test Workspace"}, headers=headers)
    assert org_res.status_code == 201
    org_id = org_res.json()["id"]

    # 3. Create Project & Service
    proj_res = client.post("/api/v1/projects", json={"organization_id": org_id, "name": "Telemetry App"}, headers=headers)
    proj_id = proj_res.json()["id"]

    envs_res = client.get(f"/api/v1/environments?project_id={proj_id}", headers=headers)
    env_id = envs_res.json()[0]["id"]

    svc_res = client.post(
        "/api/v1/services",
        json={
            "environment_id": env_id,
            "name": "Payment Service",
            "service_type": "MICROSERVICE",
            "criticality": "HIGH",
            "endpoint_url": "http://payment-service:8080",
        },
        headers=headers,
    )
    svc_id = svc_res.json()["id"]

    flow_res = client.post(
        "/api/v1/business-flows",
        json={"environment_id": env_id, "name": "Checkout Flow", "template_type": "SHOPFLOW"},
        headers=headers,
    )
    flow_id = flow_res.json()["id"]

    # 4. Create Telemetry Ingestion Source
    source_payload = {
        "organization_id": org_id,
        "name": "OTLP Production Collector",
        "source_type": "OTLP",
        "is_active": True,
        "config_json": {"protocol": "grpc", "port": 4317},
    }
    source_res = client.post("/api/v1/telemetry/sources", json=source_payload, headers=headers)
    assert source_res.status_code == 201
    source_id = source_res.json()["id"]

    # 5. List Telemetry Sources
    sources_res = client.get("/api/v1/telemetry/sources", headers=headers)
    assert sources_res.status_code == 200
    assert len(sources_res.json()) >= 1

    # 6. Test Valid Ingestion
    valid_ingest = {
        "source_id": source_id,
        "organization_id": org_id,
        "service_id": svc_id,
        "business_flow_id": flow_id,
        "event_type": "METRIC",
        "metric_name": "http_request_duration_ms",
        "metric_value": 245.5,
        "latency_ms": 245.5,
        "error_count": 0,
        "request_count": 1,
        "status_code": 200,
        "trace_id": "tr-valid-001",
        "span_id": "sp-valid-001",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    ingest_res = client.post("/api/v1/telemetry/ingest", json=valid_ingest, headers=headers)
    assert ingest_res.status_code == 200
    assert ingest_res.json()["status"] == "ACCEPTED"
    event_id = ingest_res.json()["event_id"]

    # 7. Get Telemetry Event Details
    event_detail = client.get(f"/api/v1/telemetry/events/{event_id}", headers=headers)
    assert event_detail.status_code == 200
    assert event_detail.json()["metric_name"] == "http_request_duration_ms"

    # 8. Test Validation Rules (DLQ Routing)

    # Rule: Negative Latency
    invalid_neg_latency = {
        "source_id": source_id,
        "organization_id": org_id,
        "service_id": svc_id,
        "business_flow_id": flow_id,
        "event_type": "METRIC",
        "latency_ms": -50.0,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    res_neg = client.post("/api/v1/telemetry/ingest", json=invalid_neg_latency, headers=headers)
    assert res_neg.status_code == 200
    assert res_neg.json()["status"] == "REJECTED_DLQ"
    assert res_neg.json()["validation_rule_code"] == "NEGATIVE_LATENCY"

    # Rule: Unsupported Telemetry Type
    invalid_type = {
        "source_id": source_id,
        "organization_id": org_id,
        "service_id": svc_id,
        "business_flow_id": flow_id,
        "event_type": "INVALID_TYPE",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    res_type = client.post("/api/v1/telemetry/ingest", json=invalid_type, headers=headers)
    assert res_type.status_code == 200
    assert res_type.json()["status"] == "REJECTED_DLQ"
    assert res_type.json()["validation_rule_code"] == "UNSUPPORTED_TELEMETRY_TYPE"

    # Rule: Invalid Future Timestamp (> 30s in future)
    future_ts = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    invalid_ts = {
        "source_id": source_id,
        "organization_id": org_id,
        "service_id": svc_id,
        "business_flow_id": flow_id,
        "event_type": "METRIC",
        "timestamp": future_ts,
    }
    res_ts = client.post("/api/v1/telemetry/ingest", json=invalid_ts, headers=headers)
    assert res_ts.status_code == 200
    assert res_ts.json()["status"] == "REJECTED_DLQ"
    assert res_ts.json()["validation_rule_code"] == "INVALID_TIMESTAMP"

    # Rule: Duplicate Event Signature
    dup_res = client.post("/api/v1/telemetry/ingest", json=valid_ingest, headers=headers)
    assert dup_res.status_code == 200
    assert dup_res.json()["status"] == "REJECTED_DLQ"
    assert dup_res.json()["validation_rule_code"] == "DUPLICATE_EVENT"

    # 9. Verify Dead Letter Queue Listing
    dlq_res = client.get("/api/v1/telemetry/dead-letter", headers=headers)
    assert dlq_res.status_code == 200
    assert len(dlq_res.json()) >= 4

    # 10. Verify Validation Statistics
    stats_res = client.get("/api/v1/telemetry/stats", headers=headers)
    assert stats_res.status_code == 200
    stats = stats_res.json()
    assert stats["validated_events"] >= 1
    assert stats["dead_letter_events"] >= 4
    assert "NEGATIVE_LATENCY" in stats["rejection_breakdown"]
    assert "INVALID_TIMESTAMP" in stats["rejection_breakdown"]
