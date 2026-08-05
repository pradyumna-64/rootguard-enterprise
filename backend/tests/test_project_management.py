"""Unit and integration tests for Project Management & Business Flow Studio APIs."""

import pytest
from fastapi.testclient import TestClient


def test_project_environment_and_flow_crud_flow(client: TestClient) -> None:
    # 1. Register & Login User
    reg_res = client.post(
        "/api/v1/auth/register",
        json={"email": "flowbuilder_v3.5@rootguard.enterprise", "password": "Password123!", "full_name": "Flow Builder V3.5"},
    )
    user_id = reg_res.json()["id"]

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "flowbuilder_v3.5@rootguard.enterprise", "password": "Password123!"},
    )
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    # 2. Create Workspace (Organization) & verify Workspace Owner assignment
    org_res = client.post("/api/v1/organizations", json={"name": "Sprint 3.5 Workspace"}, headers=headers)
    assert org_res.status_code == 201
    org_data = org_res.json()
    org_id = org_data["id"]

    # Check user profile memberships to verify org_admin / owner role
    profile_res = client.get("/api/v1/users/me", headers=headers)
    assert profile_res.status_code == 200
    memberships = profile_res.json()["memberships"]
    org_membership = next(m for m in memberships if m["organization_id"] == org_id)
    assert org_membership["role"]["code"] == "org_admin"

    # 3. Create Project & verify automatic 'Development' environment creation
    project_payload = {"organization_id": org_id, "name": "Payment Platform 3.5", "description": "Core payment onboarding"}
    project_res = client.post("/api/v1/projects", json=project_payload, headers=headers)
    assert project_res.status_code == 201
    project_data = project_res.json()
    project_id = project_data["id"]

    # Verify auto-created environment is 'Development' (DEV)
    envs_res = client.get(f"/api/v1/environments?project_id={project_id}", headers=headers)
    assert envs_res.status_code == 200
    envs = envs_res.json()
    assert len(envs) >= 1
    dev_env = next(e for e in envs if e["environment_type"] == "DEV")
    assert dev_env["name"] == "Development"
    env_id = dev_env["id"]

    # 4. Create Additional Environments (Testing, Staging, Production)
    test_env_res = client.post(
        "/api/v1/environments",
        json={"project_id": project_id, "name": "Staging", "environment_type": "STAGING", "region": "us-west-2"},
        headers=headers,
    )
    assert test_env_res.status_code == 201
    assert test_env_res.json()["environment_type"] == "STAGING"

    # 5. Create Business Flow with ShopFlow Starter Template
    flow_payload = {
        "environment_id": env_id,
        "name": "ShopFlow Order Processing",
        "description": "E-Commerce multi-service topology",
        "template_type": "SHOPFLOW",
        "sla_max_latency_ms": 1000,
    }
    flow_res = client.post("/api/v1/business-flows", json=flow_payload, headers=headers)
    assert flow_res.status_code == 201
    flow_data = flow_res.json()
    assert flow_data["version"] == 1
    assert flow_data["created_by"] == user_id
    
    # Verify ShopFlow topology generation (7 nodes: Customer -> Frontend -> Gateway -> Checkout -> Payment/Inventory -> Notification)
    layout = flow_data["graph_layout_json"]
    assert "nodes" in layout and len(layout["nodes"]) == 7
    assert "edges" in layout and len(layout["edges"]) == 7
    node_names = [n["name"] for n in layout["nodes"]]
    assert "Customer" in node_names
    assert "Checkout Service" in node_names
    assert "Payment Service" in node_names

    # Verify that all 7 ShopFlow services are automatically persisted to the services table for this environment
    services_res = client.get(f"/api/v1/services?environment_id={env_id}", headers=headers)
    assert services_res.status_code == 200
    services_data = services_res.json()
    assert len(services_data) == 7
    svc_names = [s["name"] for s in services_data]
    assert set(svc_names) == {
        "Customer",
        "Frontend",
        "API Gateway",
        "Checkout Service",
        "Payment Service",
        "Inventory Service",
        "Notification Service",
    }

    flow_id = flow_data["id"]

    # 6. Update Project and Environment details (CRUD)
    update_proj_res = client.put(
        f"/api/v1/projects/{project_id}",
        json={"name": "Payment Platform 3.5 Renamed", "description": "Updated description"},
        headers=headers,
    )
    assert update_proj_res.status_code == 200
    assert update_proj_res.json()["name"] == "Payment Platform 3.5 Renamed"

    # 7. Update Business Flow
    update_flow_res = client.put(
        f"/api/v1/business-flows/{flow_id}",
        json={"name": "ShopFlow Order Processing Renamed", "status": "ACTIVE"},
        headers=headers,
    )
    assert update_flow_res.status_code == 200
    assert update_flow_res.json()["name"] == "ShopFlow Order Processing Renamed"
    assert update_flow_res.json()["status"] == "ACTIVE"

    # 8. Delete Business Flow
    del_flow_res = client.delete(f"/api/v1/business-flows/{flow_id}", headers=headers)
    assert del_flow_res.status_code == 204
