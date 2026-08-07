import os
import json
from uuid import uuid4

# Use SQLite test database for standalone runtime verification
os.environ["DATABASE_URL"] = "sqlite:///./test_rootguard.db"

from fastapi.testclient import TestClient
from app.main import app

def run_runtime_verification():
    client = TestClient(app)

    # 1. Register & Login User
    user_email = f"verify_{uuid4().hex[:6]}@rootguard.enterprise"
    reg_resp = client.post(
        "/api/v1/auth/register",
        json={"email": user_email, "password": "Password123!", "full_name": "Remediation Tester"},
    )
    assert reg_resp.status_code == 201, reg_resp.text

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": user_email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200, login_resp.text
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Create Organization with unique name
    org_name = f"Remediation Org {uuid4().hex[:6]}"
    org_resp = client.post("/api/v1/organizations", json={"name": org_name}, headers=headers)
    assert org_resp.status_code == 201, org_resp.text
    org_id = org_resp.json()["id"]

    # 3. Create Project & Service
    proj_resp = client.post("/api/v1/projects", json={"organization_id": org_id, "name": "Runtime App"}, headers=headers)
    proj_id = proj_resp.json()["id"]

    env_resp = client.get(f"/api/v1/environments?project_id={proj_id}", headers=headers)
    env_id = env_resp.json()[0]["id"]

    svc_resp = client.post(
        "/api/v1/services",
        json={
            "environment_id": env_id,
            "name": "Order Service",
            "service_type": "MICROSERVICE",
            "criticality": "HIGH",
            "endpoint_url": "http://order-service:8080",
        },
        headers=headers,
    )
    svc_id = svc_resp.json()["id"]

    client.post(
        "/api/v1/business-flows",
        json={"environment_id": env_id, "name": "Order Processing Flow", "template_type": "SHOPFLOW"},
        headers=headers,
    )

    # 4. Invoke POST /api/v1/ai/remediation/verify
    verify_payload = {
        "service_id": svc_id,
        "fault_category": "LATENCY_SPIKE",
        "latency_ms": 950.0,
        "status_code": 500,
        "is_error": True,
        "reset_window": True,
    }

    verify_resp = client.post("/api/v1/ai/remediation/verify", json=verify_payload, headers=headers)
    assert verify_resp.status_code == 200, verify_resp.text

    response_data = verify_resp.json()
    print("=== SPRINT 5.3 LIVE RUNTIME VERIFICATION RESPONSE ===")
    print(json.dumps(response_data, indent=2))

if __name__ == "__main__":
    run_runtime_verification()
