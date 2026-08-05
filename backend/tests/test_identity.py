"""Unit and integration tests for Identity Module and AuditLog."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.identity import AuditLog


def test_register_login_org_and_audit_log_flow(client: TestClient, db_session: Session) -> None:
    # 1. Register User
    reg_payload = {
        "email": "auditor@rootguard.enterprise",
        "password": "SecurePassword123!",
        "full_name": "Audit Inspector",
    }
    reg_res = client.post("/api/v1/auth/register", json=reg_payload)
    assert reg_res.status_code == 201
    user_data = reg_res.json()
    user_id = user_data["id"]

    # Verify AuditLog for registration
    reg_audit = db_session.execute(
        select(AuditLog).where(AuditLog.action == "USER_REGISTERED")
    ).scalar_one_or_none()
    assert reg_audit is not None
    assert str(reg_audit.actor_id) == user_id
    assert reg_audit.resource_type == "User"

    # 2. Login User
    login_payload = {
        "email": "auditor@rootguard.enterprise",
        "password": "SecurePassword123!",
    }
    login_res = client.post("/api/v1/auth/login", json=login_payload)
    assert login_res.status_code == 200
    token_data = login_res.json()
    access_token = token_data["access_token"]
    refresh_token = token_data["refresh_token"]

    # Verify AuditLog for login
    login_audit = db_session.execute(
        select(AuditLog).where(AuditLog.action == "USER_LOGIN")
    ).scalar_one_or_none()
    assert login_audit is not None
    assert str(login_audit.actor_id) == user_id

    # 3. Create Organization
    headers = {"Authorization": f"Bearer {access_token}"}
    org_payload = {"name": "Audit Security Systems"}
    org_res = client.post("/api/v1/organizations", json=org_payload, headers=headers)
    assert org_res.status_code == 201
    org_data = org_res.json()
    org_id = org_data["id"]

    # Verify AuditLog for Organization Creation
    org_audit = db_session.execute(
        select(AuditLog).where(AuditLog.action == "ORGANIZATION_CREATED")
    ).scalar_one_or_none()
    assert org_audit is not None
    assert str(org_audit.actor_id) == user_id
    assert str(org_audit.organization_id) == org_id
    assert org_audit.metadata_json["name"] == org_payload["name"]

    # 4. Refresh Token Flow
    refresh_res = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert refresh_res.status_code == 200

    # 5. Logout
    logout_res = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": refresh_res.json()["refresh_token"]},
        headers={"Authorization": f"Bearer {refresh_res.json()['access_token']}"},
    )
    assert logout_res.status_code == 200

    # Verify AuditLog for Logout
    logout_audit = db_session.execute(
        select(AuditLog).where(AuditLog.action == "USER_LOGOUT")
    ).scalar_one_or_none()
    assert logout_audit is not None
    assert str(logout_audit.actor_id) == user_id
