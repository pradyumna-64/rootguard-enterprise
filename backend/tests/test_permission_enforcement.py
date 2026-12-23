"""Integration tests for consistent permission enforcement via RequirePermission (RG-SEC-002)."""

import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.identity import Organization, OrganizationMember, Permission, Role, User


def create_test_user(client: TestClient, db: Session, email_prefix: str, is_superuser: bool = False) -> tuple[str, User]:
    """Helper to register/create user and return (token, user)."""
    email = f"{email_prefix}_{uuid.uuid4().hex[:6]}@enterprise.io"
    password = "SecurePassword123!"
    reg_resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": f"User {email_prefix}"},
    )
    assert reg_resp.status_code == 201

    user = db.query(User).filter(User.email == email).first()
    if is_superuser:
        user.is_superuser = True
        db.commit()
        db.refresh(user)

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    return token, user


def create_test_org(db: Session, org_name: str) -> Organization:
    """Helper to create an organization directly."""
    org = Organization(name=org_name, slug=f"org-{uuid.uuid4().hex[:8]}")
    db.add(org)
    db.commit()
    db.refresh(org)
    return org


def test_user_without_org_membership_denied(client: TestClient, db_session: Session):
    """Test 1: Non-member user is denied access to all protected organization operations with 403."""
    token, _ = create_test_user(client, db_session, "non_member")
    org = create_test_org(db_session, "Protected Org 1")
    headers = {"Authorization": f"Bearer {token}"}

    # GET
    res_get = client.get(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_get.status_code == 403
    assert res_get.json()["detail"] == "Not authorized for this organization."

    # PUT
    res_put = client.put(f"/api/v1/organizations/{org.id}", json={"name": "Hacked Name"}, headers=headers)
    assert res_put.status_code == 403
    assert res_put.json()["detail"] == "Not authorized for this organization."

    # DELETE
    res_del = client.delete(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_del.status_code == 403
    assert res_del.json()["detail"] == "Not authorized for this organization."

    # POST invite
    res_inv = client.post(
        f"/api/v1/organizations/{org.id}/invite",
        json={"email": "guest@enterprise.io", "role_code": "org_member"},
        headers=headers,
    )
    assert res_inv.status_code == 403
    assert res_inv.json()["detail"] == "Not authorized for this organization."


def test_member_without_permissions_denied_read_and_write(client: TestClient, db_session: Session):
    """Test 2: Member with role lacking read and write permissions is denied both read and write operations."""
    token, user = create_test_user(client, db_session, "noperm_member")
    org = create_test_org(db_session, "Protected Org 2")

    # Assign role with empty permissions
    role = Role(name="Bare Member", code="bare_member", organization_id=org.id)
    db_session.add(role)
    db_session.commit()
    db_session.refresh(role)

    mem = OrganizationMember(organization_id=org.id, user_id=user.id, role_id=role.id)
    db_session.add(mem)
    db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}

    # Read denied
    res_get = client.get(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_get.status_code == 403
    assert "Missing required permission: 'org:read'" in res_get.json()["detail"]

    # Write (update) denied
    res_put = client.put(f"/api/v1/organizations/{org.id}", json={"name": "New Name"}, headers=headers)
    assert res_put.status_code == 403
    assert "Missing required permission: 'org:write'" in res_put.json()["detail"]

    # Write (delete) denied
    res_del = client.delete(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_del.status_code == 403
    assert "Missing required permission: 'org:write'" in res_del.json()["detail"]

    # Write (invite) denied
    res_inv = client.post(
        f"/api/v1/organizations/{org.id}/invite",
        json={"email": "newbie@enterprise.io", "role_code": "org_member"},
        headers=headers,
    )
    assert res_inv.status_code == 403
    assert "Missing required permission: 'org:write'" in res_inv.json()["detail"]


def test_member_with_read_permission_allowed_read_denied_write(client: TestClient, db_session: Session):
    """Test 3: Member with read permission can read organization, but is denied write/mutation operations."""
    token, user = create_test_user(client, db_session, "reader_member")
    org = create_test_org(db_session, "Protected Org 3")

    perm_read = Permission(name="Organization Read", code="org:read")
    db_session.add(perm_read)
    db_session.commit()
    db_session.refresh(perm_read)

    role_reader = Role(name="Reader", code="role_reader", organization_id=org.id)
    role_reader.permissions.append(perm_read)
    db_session.add(role_reader)
    db_session.commit()
    db_session.refresh(role_reader)

    mem = OrganizationMember(organization_id=org.id, user_id=user.id, role_id=role_reader.id)
    db_session.add(mem)
    db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}

    # Positive test: Read succeeds
    res_get = client.get(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_get.status_code == 200
    assert res_get.json()["id"] == str(org.id)
    assert res_get.json()["name"] == org.name

    # Negative test: Update denied
    res_put = client.put(f"/api/v1/organizations/{org.id}", json={"name": "Renamed By Reader"}, headers=headers)
    assert res_put.status_code == 403
    assert "Missing required permission: 'org:write'" in res_put.json()["detail"]

    # Negative test: Delete denied
    res_del = client.delete(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_del.status_code == 403
    assert "Missing required permission: 'org:write'" in res_del.json()["detail"]

    # Negative test: Invite denied
    res_inv = client.post(
        f"/api/v1/organizations/{org.id}/invite",
        json={"email": "newbie@enterprise.io", "role_code": "org_member"},
        headers=headers,
    )
    assert res_inv.status_code == 403
    assert "Missing required permission: 'org:write'" in res_inv.json()["detail"]


def test_member_with_unprefixed_read_permission_allowed(client: TestClient, db_session: Session):
    """Test 4: Canonical permission code 'read' matches required permission 'org:read'."""
    token, user = create_test_user(client, db_session, "canonical_reader")
    org = create_test_org(db_session, "Protected Org 4")

    perm_read = Permission(name="Read", code="read")
    db_session.add(perm_read)
    db_session.commit()
    db_session.refresh(perm_read)

    role = Role(name="Reader Unprefixed", code="reader_unprefixed", organization_id=org.id)
    role.permissions.append(perm_read)
    db_session.add(role)
    db_session.commit()
    db_session.refresh(role)

    mem = OrganizationMember(organization_id=org.id, user_id=user.id, role_id=role.id)
    db_session.add(mem)
    db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}
    res_get = client.get(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_get.status_code == 200
    assert res_get.json()["id"] == str(org.id)


def test_member_with_write_permission_allowed_write_operations(client: TestClient, db_session: Session):
    """Test 5: Member with write permission can update, invite, and delete organization."""
    token, user = create_test_user(client, db_session, "writer_member")
    org = create_test_org(db_session, "Protected Org 5")

    perm_write = Permission(name="Organization Write", code="org:write")
    db_session.add(perm_write)
    db_session.commit()
    db_session.refresh(perm_write)

    role_writer = Role(name="Writer", code="role_writer", organization_id=org.id)
    role_writer.permissions.append(perm_write)
    db_session.add(role_writer)
    db_session.commit()
    db_session.refresh(role_writer)

    mem = OrganizationMember(organization_id=org.id, user_id=user.id, role_id=role_writer.id)
    db_session.add(mem)
    db_session.commit()

    # Pre-register user to be invited
    _, target_user = create_test_user(client, db_session, "invited_user")

    headers = {"Authorization": f"Bearer {token}"}

    # 1. Update organization
    res_put = client.put(f"/api/v1/organizations/{org.id}", json={"name": "Org 5 Updated Name"}, headers=headers)
    assert res_put.status_code == 200
    assert res_put.json()["name"] == "Org 5 Updated Name"

    # 2. Invite member
    res_inv = client.post(
        f"/api/v1/organizations/{org.id}/invite",
        json={"email": target_user.email, "role_code": "org_member"},
        headers=headers,
    )
    assert res_inv.status_code == 200
    assert res_inv.json()["invited_email"] == target_user.email

    # 3. Delete organization
    res_del = client.delete(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_del.status_code == 204


def test_org_admin_role_implicitly_granted_all_permissions(client: TestClient, db_session: Session):
    """Test 6: User with org_admin role is implicitly authorized for all read and write operations."""
    token, user = create_test_user(client, db_session, "org_admin_user")
    org = create_test_org(db_session, "Protected Org 6")

    role_admin = Role(name="Org Admin", code="org_admin", organization_id=org.id)
    db_session.add(role_admin)
    db_session.commit()
    db_session.refresh(role_admin)

    mem = OrganizationMember(organization_id=org.id, user_id=user.id, role_id=role_admin.id)
    db_session.add(mem)
    db_session.commit()

    _, target_user = create_test_user(client, db_session, "admin_invited")

    headers = {"Authorization": f"Bearer {token}"}

    # Read succeeds
    res_get = client.get(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_get.status_code == 200

    # Update succeeds
    res_put = client.put(f"/api/v1/organizations/{org.id}", json={"name": "Org 6 Admin Update"}, headers=headers)
    assert res_put.status_code == 200

    # Invite succeeds
    res_inv = client.post(
        f"/api/v1/organizations/{org.id}/invite",
        json={"email": target_user.email, "role_code": "org_member"},
        headers=headers,
    )
    assert res_inv.status_code == 200

    # Delete succeeds
    res_del = client.delete(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_del.status_code == 204


def test_superuser_break_glass_access_granted(client: TestClient, db_session: Session):
    """Test 7: Platform superuser has break-glass authorization for read and write operations."""
    token, user = create_test_user(client, db_session, "superuser_tester", is_superuser=True)
    org = create_test_org(db_session, "Protected Org 7")
    headers = {"Authorization": f"Bearer {token}"}

    # Superuser has access even without explicit membership in org
    res_get = client.get(f"/api/v1/organizations/{org.id}", headers=headers)
    assert res_get.status_code == 200

    res_put = client.put(f"/api/v1/organizations/{org.id}", json={"name": "Org 7 Superuser Edit"}, headers=headers)
    assert res_put.status_code == 200
    assert res_put.json()["name"] == "Org 7 Superuser Edit"


# -----------------------------------------------------------------------------
# RG-SEC-002B: Operational Authorization Hardening Regression Tests
# -----------------------------------------------------------------------------

from app.models.incident import IncidentRecord
from app.models.remediation import RemediationExecutionRecord
from app.models.governance import GovernanceApprovalRequest
from app.models.slo import SLODefinitionRecord, ReliabilityPolicyRecord
from app.models.post_mortem import PreventiveGuardrailRecord


def assign_role_with_permissions(
    db: Session,
    user: User,
    org: Organization,
    role_code: str,
    permissions_list: list[str] = None,
) -> OrganizationMember:
    """Helper to assign a role with explicit permissions to a user within an organization."""
    role = Role(
        name=role_code.replace("_", " ").title(),
        code=role_code,
        organization_id=org.id,
    )
    db.add(role)
    if permissions_list:
        for pcode in permissions_list:
            perm = db.query(Permission).filter(Permission.code == pcode).first()
            if not perm:
                perm = Permission(name=pcode, code=pcode)
                db.add(perm)
                db.flush()
            role.permissions.append(perm)
    db.commit()
    db.refresh(role)

    member = OrganizationMember(
        organization_id=org.id,
        user_id=user.id,
        role_id=role.id,
    )
    db.add(member)
    db.commit()
    db.refresh(member)
    return member


def test_authorized_incident_status_mutation(client: TestClient, db_session: Session):
    """Test 8: Authorized user with incident:write permission can mutate incident status."""
    token, user = create_test_user(client, db_session, "inc_op_auth")
    org = create_test_org(db_session, "Incident Org Auth")
    assign_role_with_permissions(db_session, user, org, "operator", ["incident:write"])

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="Payment Latency Breach",
        severity="HIGH",
        status="OPEN",
        p99_latency_ms=850.0,
        error_rate=4.2,
    )
    db_session.add(inc)
    db_session.commit()
    db_session.refresh(inc)

    headers = {"Authorization": f"Bearer {token}"}
    res = client.patch(
        f"/api/v1/incidents/{inc.id}/status",
        headers=headers,
        json={"status": "INVESTIGATING"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "INVESTIGATING"

    db_session.refresh(inc)
    assert inc.status == "INVESTIGATING"


def test_unauthorized_incident_status_mutation(client: TestClient, db_session: Session):
    """Test 9: Member without incident:write is denied with 403 and incident state remains unchanged."""
    token, user = create_test_user(client, db_session, "inc_op_unauth")
    org = create_test_org(db_session, "Incident Org Unauth")
    assign_role_with_permissions(db_session, user, org, "viewer", ["incident:read"])

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="Unauthorized Status Change Incident",
        severity="HIGH",
        status="OPEN",
        p99_latency_ms=500.0,
        error_rate=2.0,
    )
    db_session.add(inc)
    db_session.commit()
    db_session.refresh(inc)

    headers = {"Authorization": f"Bearer {token}"}
    res = client.patch(
        f"/api/v1/incidents/{inc.id}/status",
        headers=headers,
        json={"status": "RESOLVED"},
    )
    assert res.status_code == 403
    assert "Missing required permission: 'incident:write'" in res.json()["detail"]

    db_session.refresh(inc)
    assert inc.status == "OPEN"


def test_unauthorized_incident_severity_mutation(client: TestClient, db_session: Session):
    """Test 10: Member without incident:write is denied with 403 and severity remains unchanged."""
    token, user = create_test_user(client, db_session, "inc_sev_unauth")
    org = create_test_org(db_session, "Incident Org Sev Unauth")
    assign_role_with_permissions(db_session, user, org, "viewer", ["incident:read"])

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="Severity Mutation Incident",
        severity="MEDIUM",
        status="OPEN",
        p99_latency_ms=300.0,
        error_rate=1.0,
    )
    db_session.add(inc)
    db_session.commit()
    db_session.refresh(inc)

    headers = {"Authorization": f"Bearer {token}"}
    res = client.patch(
        f"/api/v1/incidents/{inc.id}/severity",
        headers=headers,
        json={"severity": "CRITICAL"},
    )
    assert res.status_code == 403
    assert "Missing required permission: 'incident:write'" in res.json()["detail"]

    db_session.refresh(inc)
    assert inc.severity == "MEDIUM"


def test_foreign_tenant_incident_mutation(client: TestClient, db_session: Session):
    """Test 11: User from Tenant B cannot mutate Tenant A's incident -> returns 404, DB unchanged."""
    token_b, user_b = create_test_user(client, db_session, "tenant_b_inc")
    org_a = create_test_org(db_session, "Tenant A Org Inc")
    org_b = create_test_org(db_session, "Tenant B Org Inc")
    assign_role_with_permissions(db_session, user_b, org_b, "org_admin")

    inc_a = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org_a.id,
        title="Tenant A Incident",
        severity="HIGH",
        status="OPEN",
        p99_latency_ms=600.0,
        error_rate=3.0,
    )
    db_session.add(inc_a)
    db_session.commit()
    db_session.refresh(inc_a)

    headers_b = {"Authorization": f"Bearer {token_b}"}
    res_status = client.patch(
        f"/api/v1/incidents/{inc_a.id}/status",
        headers=headers_b,
        json={"status": "RESOLVED"},
    )
    assert res_status.status_code == 404

    res_sev = client.patch(
        f"/api/v1/incidents/{inc_a.id}/severity",
        headers=headers_b,
        json={"severity": "LOW"},
    )
    assert res_sev.status_code == 404

    db_session.refresh(inc_a)
    assert inc_a.status == "OPEN"
    assert inc_a.severity == "HIGH"


def test_authorized_remediation_retry(client: TestClient, db_session: Session, monkeypatch):
    """Test 12: Authorized user with remediation:execute permission can retry failed remediation."""
    from unittest.mock import AsyncMock

    monkeypatch.setattr(
        "app.workers.remediation_worker.process_remediation_execution_closed_loop",
        AsyncMock(return_value=True),
    )
    token, user = create_test_user(client, db_session, "rem_op_auth")
    org = create_test_org(db_session, "Remediation Org Auth")
    assign_role_with_permissions(db_session, user, org, "operator", ["remediation:execute"])

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="Remediation Incident Auth",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc)
    db_session.commit()

    plan_id = f"PLAN-{uuid.uuid4().hex[:6]}"
    gov_req = GovernanceApprovalRequest(
        id=f"GOV-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id=plan_id,
        status="APPROVED",
        sign_off_level="SRE_MANAGER",
    )
    db_session.add(gov_req)
    db_session.commit()

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id=plan_id,
        governance_request_id=gov_req.id,
        status="FAILED",
        retry_count=0,
        step_details=[
            {"order": 1, "description": "Restart container", "action": "RESTART_CONTAINER", "target": "payment-gateway", "status": "PENDING"}
        ],
    )
    db_session.add(exec_rec)
    db_session.commit()
    db_session.refresh(exec_rec)

    headers = {"Authorization": f"Bearer {token}"}
    res = client.post(
        f"/api/v1/remediation/executions/{exec_rec.id}/retry",
        headers=headers,
        json={},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "PENDING"
    assert res.json()["retry_count"] == 1

    db_session.refresh(exec_rec)
    assert exec_rec.retry_count == 1
    assert exec_rec.status in ["PENDING", "SUCCESS", "EXECUTING"]


def test_unauthorized_remediation_retry(client: TestClient, db_session: Session):
    """Test 13: User lacking remediation:execute is rejected with 403, state and retry_count unchanged."""
    token, user = create_test_user(client, db_session, "rem_op_unauth")
    org = create_test_org(db_session, "Remediation Org Unauth")
    assign_role_with_permissions(db_session, user, org, "viewer", ["remediation:read"])

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id="INC-UNAUTH",
        remediation_plan_id="PLAN-UNAUTH",
        governance_request_id="GOV-UNAUTH",
        status="FAILED",
        retry_count=0,
    )
    db_session.add(exec_rec)
    db_session.commit()
    db_session.refresh(exec_rec)

    headers = {"Authorization": f"Bearer {token}"}
    res = client.post(
        f"/api/v1/remediation/executions/{exec_rec.id}/retry",
        headers=headers,
        json={},
    )
    assert res.status_code == 403
    assert "Missing required permission: 'remediation:execute'" in res.json()["detail"]

    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert exec_rec.retry_count == 0


def test_retry_without_valid_governance_approval_remains_blocked(client: TestClient, db_session: Session):
    """Test 14: Retry with associated DUAL_PERSON governance sign-off remains blocked with 403."""
    token, user = create_test_user(client, db_session, "rem_dual_blocked")
    org = create_test_org(db_session, "Remediation Org Dual")
    assign_role_with_permissions(db_session, user, org, "sre_lead", ["remediation:execute"])

    gov_req = GovernanceApprovalRequest(
        id=f"GOV-REQ-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id="INC-DUAL-PERSON",
        remediation_plan_id="PLAN-DUAL",
        status="PENDING",
        sign_off_level="DUAL_PERSON",
    )
    db_session.add(gov_req)
    db_session.commit()

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id="INC-DUAL-PERSON",
        remediation_plan_id="PLAN-DUAL",
        governance_request_id=gov_req.id,
        status="FAILED",
        retry_count=0,
    )
    db_session.add(exec_rec)
    db_session.commit()
    db_session.refresh(exec_rec)

    headers = {"Authorization": f"Bearer {token}"}
    res = client.post(
        f"/api/v1/remediation/executions/{exec_rec.id}/retry",
        headers=headers,
        json={},
    )
    assert res.status_code == 403
    assert "dual_person" in res.json()["detail"].lower()

    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert exec_rec.retry_count == 0


def test_unauthorized_slo_creation(client: TestClient, db_session: Session):
    """Test 15: User lacking slo:write is denied SLO creation with 403, 0 records created."""
    token, user = create_test_user(client, db_session, "slo_viewer_unauth")
    org = create_test_org(db_session, "SLO Org Unauth")
    assign_role_with_permissions(db_session, user, org, "viewer", ["slo:read"])

    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "slo_name": "Unauthorized API Latency",
        "slo_type": "LATENCY",
        "target_percentage": 99.0,
        "threshold_value": 300.0,
        "comparison_operator": "<=",
        "minimum_sample_count": 5,
    }
    res = client.post(f"/api/v1/slos?organization_id={org.id}", headers=headers, json=payload)
    assert res.status_code == 403
    assert "Missing required permission: 'slo:write'" in res.json()["detail"]

    count = db_session.query(SLODefinitionRecord).filter(SLODefinitionRecord.organization_id == org.id).count()
    assert count == 0


def test_authorized_slo_creation(client: TestClient, db_session: Session):
    """Test 16: Authorized user with slo:write permission successfully creates SLO."""
    token, user = create_test_user(client, db_session, "slo_eng_auth")
    org = create_test_org(db_session, "SLO Org Auth")
    assign_role_with_permissions(db_session, user, org, "sre", ["slo:write"])

    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "slo_name": "Authorized API Latency",
        "slo_type": "LATENCY",
        "target_percentage": 99.5,
        "threshold_value": 250.0,
        "comparison_operator": "<=",
        "minimum_sample_count": 5,
    }
    res = client.post(f"/api/v1/slos?organization_id={org.id}", headers=headers, json=payload)
    assert res.status_code == 201
    assert res.json()["slo_name"] == "Authorized API Latency"
    assert res.json()["organization_id"] == str(org.id)

    slo_rec = db_session.query(SLODefinitionRecord).filter(
        SLODefinitionRecord.organization_id == org.id,
        SLODefinitionRecord.slo_name == "Authorized API Latency",
    ).first()
    assert slo_rec is not None


def test_unauthorized_reliability_policy_decision(client: TestClient, db_session: Session):
    """Test 17: User lacking policy:write cannot submit reliability policy decision -> 403, state unchanged."""
    token, user = create_test_user(client, db_session, "pol_viewer_unauth")
    org = create_test_org(db_session, "Policy Org Unauth")
    assign_role_with_permissions(db_session, user, org, "viewer", ["policy:read"])

    slo = SLODefinitionRecord(
        id=f"SLO-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        slo_name="Policy Test SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.9,
    )
    db_session.add(slo)
    db_session.commit()

    policy = ReliabilityPolicyRecord(
        id=f"RLP-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        slo_id=slo.id,
        policy_name="Reliability Policy Test",
        trigger_budget_status="BREACHING",
        action_type="RECOMMEND_GUARDRAIL_REVIEW",
        status="PROPOSED",
    )
    db_session.add(policy)
    db_session.commit()
    db_session.refresh(policy)

    headers = {"Authorization": f"Bearer {token}"}
    res = client.post(
        f"/api/v1/reliability-policies/{policy.id}/decision",
        headers=headers,
        json={"decision": "APPROVE"},
    )
    assert res.status_code == 403
    assert "Missing required permission: 'policy:write'" in res.json()["detail"]

    db_session.refresh(policy)
    assert policy.status == "PROPOSED"
    assert policy.reviewer is None


def test_unauthorized_guardrail_decision(client: TestClient, db_session: Session):
    """Test 18: User lacking guardrail:write is denied guardrail decision with 403, state unchanged."""
    token, user = create_test_user(client, db_session, "gr_dec_unauth")
    org = create_test_org(db_session, "Guardrail Org Dec Unauth")
    assign_role_with_permissions(db_session, user, org, "viewer", ["guardrail:read"])

    guardrail = PreventiveGuardrailRecord(
        id=f"PGR-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        rule_signature=f"sig-{uuid.uuid4().hex[:16]}",
        guardrail_name="Test Latency Guardrail",
        metric_name="http_request_duration",
        comparison_operator=">=",
        threshold_value=1200.0,
        rationale="Prevent latency spike",
        expected_prevention_benefit="Prevents cascading degradation",
        status="PROPOSED",
    )
    db_session.add(guardrail)
    db_session.commit()
    db_session.refresh(guardrail)

    headers = {"Authorization": f"Bearer {token}"}
    res = client.post(
        f"/api/v1/guardrails/{guardrail.id}/decision",
        headers=headers,
        json={"decision": "APPROVE"},
    )
    assert res.status_code == 403
    assert "Missing required permission: 'guardrail:write'" in res.json()["detail"]

    db_session.refresh(guardrail)
    assert guardrail.status == "PROPOSED"
    assert guardrail.reviewer is None


def test_unauthorized_guardrail_activation_deactivation(client: TestClient, db_session: Session):
    """Test 19: User lacking guardrail:write is denied activate/deactivate with 403, state unchanged."""
    token, user = create_test_user(client, db_session, "gr_act_unauth")
    org = create_test_org(db_session, "Guardrail Org Act Unauth")
    assign_role_with_permissions(db_session, user, org, "viewer", ["guardrail:read"])

    guardrail = PreventiveGuardrailRecord(
        id=f"PGR-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        rule_signature=f"sig-{uuid.uuid4().hex[:16]}",
        guardrail_name="Approved Guardrail",
        metric_name="http_request_duration",
        comparison_operator=">=",
        threshold_value=1500.0,
        rationale="Approved rule",
        expected_prevention_benefit="Prevents saturation",
        status="APPROVED",
    )
    db_session.add(guardrail)
    db_session.commit()
    db_session.refresh(guardrail)

    headers = {"Authorization": f"Bearer {token}"}

    # Activation denied
    res_act = client.post(f"/api/v1/guardrails/{guardrail.id}/activate", headers=headers)
    assert res_act.status_code == 403
    assert "Missing required permission: 'guardrail:write'" in res_act.json()["detail"]
    db_session.refresh(guardrail)
    assert guardrail.status == "APPROVED"

    # Set to ACTIVE directly in db to test deactivation
    guardrail.status = "ACTIVE"
    db_session.commit()
    db_session.refresh(guardrail)

    # Deactivation denied
    res_deact = client.post(f"/api/v1/guardrails/{guardrail.id}/deactivate", headers=headers)
    assert res_deact.status_code == 403
    assert "Missing required permission: 'guardrail:write'" in res_deact.json()["detail"]
    db_session.refresh(guardrail)
    assert guardrail.status == "ACTIVE"


def test_foreign_tenant_guardrail_and_policy_access(client: TestClient, db_session: Session):
    """Test 20: Foreign tenant attempts to access guardrail or reliability policy -> returns 404."""
    token_b, user_b = create_test_user(client, db_session, "tenant_b_assets")
    org_a = create_test_org(db_session, "Org A Foreign Assets")
    org_b = create_test_org(db_session, "Org B Foreign Assets")
    assign_role_with_permissions(db_session, user_b, org_b, "org_admin")

    # Org A resources
    slo_a = SLODefinitionRecord(
        id=f"SLO-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org_a.id,
        slo_name="Org A SLO Foreign",
        slo_type="AVAILABILITY",
        target_percentage=99.9,
    )
    db_session.add(slo_a)
    db_session.commit()

    policy_a = ReliabilityPolicyRecord(
        id=f"RLP-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org_a.id,
        slo_id=slo_a.id,
        policy_name="Org A Policy Foreign",
        trigger_budget_status="BREACHING",
        action_type="RECOMMEND_GUARDRAIL_REVIEW",
        status="PROPOSED",
    )
    guardrail_a = PreventiveGuardrailRecord(
        id=f"PGR-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org_a.id,
        rule_signature=f"sig-{uuid.uuid4().hex[:16]}",
        guardrail_name="Org A Guardrail Foreign",
        metric_name="http_request_duration",
        comparison_operator=">=",
        threshold_value=1200.0,
        rationale="Org A rationale",
        expected_prevention_benefit="Benefit A",
        status="PROPOSED",
    )
    db_session.add_all([policy_a, guardrail_a])
    db_session.commit()
    db_session.refresh(policy_a)
    db_session.refresh(guardrail_a)

    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Foreign tenant policy decision -> 404
    res_pol = client.post(
        f"/api/v1/reliability-policies/{policy_a.id}/decision",
        headers=headers_b,
        json={"decision": "APPROVE"},
    )
    assert res_pol.status_code == 404

    # Foreign tenant guardrail decision -> 404
    res_gr_dec = client.post(
        f"/api/v1/guardrails/{guardrail_a.id}/decision",
        headers=headers_b,
        json={"decision": "APPROVE"},
    )
    assert res_gr_dec.status_code == 404

    # Foreign tenant guardrail activate -> 404
    res_gr_act = client.post(
        f"/api/v1/guardrails/{guardrail_a.id}/activate",
        headers=headers_b,
    )
    assert res_gr_act.status_code == 404

    # Foreign tenant guardrail deactivate -> 404
    res_gr_deact = client.post(
        f"/api/v1/guardrails/{guardrail_a.id}/deactivate",
        headers=headers_b,
    )
    assert res_gr_deact.status_code == 404

    # Verify Org A records unchanged
    db_session.refresh(policy_a)
    db_session.refresh(guardrail_a)
    assert policy_a.status == "PROPOSED"
    assert guardrail_a.status == "PROPOSED"


def test_existing_authorized_administrative_workflows(client: TestClient, db_session: Session):
    """Test 21: Organization admin can execute all operational mutations across domains without regression."""
    token, user = create_test_user(client, db_session, "org_admin_workflows")
    org = create_test_org(db_session, "Admin Workflows Org")
    assign_role_with_permissions(db_session, user, org, "org_admin")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Incident status & severity mutation
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="Admin Incident Workflow",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc)
    db_session.commit()

    res_status = client.patch(f"/api/v1/incidents/{inc.id}/status", headers=headers, json={"status": "INVESTIGATING"})
    assert res_status.status_code == 200
    assert res_status.json()["status"] == "INVESTIGATING"

    res_sev = client.patch(f"/api/v1/incidents/{inc.id}/severity", headers=headers, json={"severity": "CRITICAL"})
    assert res_sev.status_code == 200
    assert res_sev.json()["severity"] == "CRITICAL"

    # 2. Remediation retry
    plan_id = f"PLAN-{uuid.uuid4().hex[:6]}"
    gov_req = GovernanceApprovalRequest(
        id=f"GOV-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id=plan_id,
        status="APPROVED",
        sign_off_level="SRE_MANAGER",
    )
    db_session.add(gov_req)
    db_session.commit()

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id=plan_id,
        governance_request_id=gov_req.id,
        status="FAILED",
        retry_count=0,
        step_details=[
            {"order": 1, "description": "Restart container", "action": "RESTART_CONTAINER", "target": "payment-gateway", "status": "PENDING"}
        ],
    )
    db_session.add(exec_rec)
    db_session.commit()

    res_retry = client.post(f"/api/v1/remediation/executions/{exec_rec.id}/retry", headers=headers, json={})
    assert res_retry.status_code == 200
    assert res_retry.json()["status"] == "PENDING"

    # 3. SLO creation
    res_slo = client.post(
        f"/api/v1/slos?organization_id={org.id}",
        headers=headers,
        json={
            "slo_name": "Admin SLO Target",
            "slo_type": "AVAILABILITY",
            "target_percentage": 99.9,
            "minimum_sample_count": 5,
        },
    )
    assert res_slo.status_code == 201
    slo_id = res_slo.json()["id"]

    # 4. Reliability policy decision
    policy = ReliabilityPolicyRecord(
        id=f"RLP-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        slo_id=slo_id,
        policy_name="Admin Policy Workflow",
        trigger_budget_status="BREACHING",
        action_type="RECOMMEND_GUARDRAIL_REVIEW",
        status="PROPOSED",
    )
    db_session.add(policy)
    db_session.commit()

    res_pol = client.post(
        f"/api/v1/reliability-policies/{policy.id}/decision",
        headers=headers,
        json={"decision": "APPROVE"},
    )
    assert res_pol.status_code == 200
    assert res_pol.json()["status"] == "APPROVED"

    # 5. Guardrail decision, activate, deactivate
    guardrail = PreventiveGuardrailRecord(
        id=f"PGR-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        rule_signature=f"sig-{uuid.uuid4().hex[:16]}",
        guardrail_name="Admin Guardrail Workflow",
        metric_name="http_request_duration",
        comparison_operator=">=",
        threshold_value=1500.0,
        rationale="Admin rationale",
        expected_prevention_benefit="Admin benefit",
        status="PROPOSED",
    )
    db_session.add(guardrail)
    db_session.commit()

    res_gr_dec = client.post(
        f"/api/v1/guardrails/{guardrail.id}/decision",
        headers=headers,
        json={"decision": "APPROVE"},
    )
    assert res_gr_dec.status_code == 200
    assert res_gr_dec.json()["status"] == "APPROVED"

    res_gr_act = client.post(f"/api/v1/guardrails/{guardrail.id}/activate", headers=headers)
    assert res_gr_act.status_code == 200
    assert res_gr_act.json()["status"] == "ACTIVE"

    res_gr_deact = client.post(f"/api/v1/guardrails/{guardrail.id}/deactivate", headers=headers)
    assert res_gr_deact.status_code == 200


# -----------------------------------------------------------------------------
# RG-SEC-002B-FIX: Narrow Operational Permission Aliases Regression Tests
# -----------------------------------------------------------------------------


def test_generic_write_cannot_modify_incidents(client: TestClient, db_session: Session):
    """Test 22: User with only generic 'write' permission cannot modify incident status or severity."""
    token, user = create_test_user(client, db_session, "gw_inc_unauth")
    org = create_test_org(db_session, "Generic Write Incident Org")
    assign_role_with_permissions(db_session, user, org, "generic_writer", ["write"])

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="Generic Write Incident Test",
        severity="HIGH",
        status="OPEN",
        p99_latency_ms=750.0,
        error_rate=3.5,
    )
    db_session.add(inc)
    db_session.commit()
    db_session.refresh(inc)

    headers = {"Authorization": f"Bearer {token}"}

    # Status mutation attempt -> 403
    res_status = client.patch(
        f"/api/v1/incidents/{inc.id}/status",
        headers=headers,
        json={"status": "INVESTIGATING"},
    )
    assert res_status.status_code == 403
    assert "Missing required permission: 'incident:write'" in res_status.json()["detail"]

    # Severity mutation attempt -> 403
    res_sev = client.patch(
        f"/api/v1/incidents/{inc.id}/severity",
        headers=headers,
        json={"severity": "CRITICAL"},
    )
    assert res_sev.status_code == 403
    assert "Missing required permission: 'incident:write'" in res_sev.json()["detail"]

    # Verify database state unchanged
    db_session.refresh(inc)
    assert inc.status == "OPEN"
    assert inc.severity == "HIGH"


def test_generic_write_cannot_retry_remediation(client: TestClient, db_session: Session):
    """Test 23: User with only generic 'write' permission cannot retry remediation executions."""
    token, user = create_test_user(client, db_session, "gw_rem_unauth")
    org = create_test_org(db_session, "Generic Write Remediation Org")
    assign_role_with_permissions(db_session, user, org, "generic_writer", ["write"])

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id="INC-GW-TEST",
        remediation_plan_id="PLAN-GW-TEST",
        governance_request_id="GOV-GW-TEST",
        status="FAILED",
        retry_count=0,
    )
    db_session.add(exec_rec)
    db_session.commit()
    db_session.refresh(exec_rec)

    headers = {"Authorization": f"Bearer {token}"}
    res = client.post(
        f"/api/v1/remediation/executions/{exec_rec.id}/retry",
        headers=headers,
        json={},
    )
    assert res.status_code == 403
    assert "Missing required permission: 'remediation:execute'" in res.json()["detail"]

    # Verify database state and retry_count unchanged
    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert exec_rec.retry_count == 0


def test_generic_write_cannot_create_slos(client: TestClient, db_session: Session):
    """Test 24: User with only generic 'write' permission cannot create SLOs."""
    token, user = create_test_user(client, db_session, "gw_slo_unauth")
    org = create_test_org(db_session, "Generic Write SLO Org")
    assign_role_with_permissions(db_session, user, org, "generic_writer", ["write"])

    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "slo_name": "Generic Write Denied Latency",
        "slo_type": "LATENCY",
        "target_percentage": 99.0,
        "threshold_value": 300.0,
        "comparison_operator": "<=",
        "minimum_sample_count": 5,
    }
    res = client.post(f"/api/v1/slos?organization_id={org.id}", headers=headers, json=payload)
    assert res.status_code == 403
    assert "Missing required permission: 'slo:write'" in res.json()["detail"]

    # Verify 0 records created in database
    count = db_session.query(SLODefinitionRecord).filter(SLODefinitionRecord.organization_id == org.id).count()
    assert count == 0


def test_generic_write_cannot_decide_reliability_policies(client: TestClient, db_session: Session):
    """Test 25: User with only generic 'write' permission cannot decide reliability policies."""
    token, user = create_test_user(client, db_session, "gw_pol_unauth")
    org = create_test_org(db_session, "Generic Write Policy Org")
    assign_role_with_permissions(db_session, user, org, "generic_writer", ["write"])

    policy = ReliabilityPolicyRecord(
        id=f"RLP-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        slo_id=f"SLO-{uuid.uuid4().hex[:8].upper()}",
        policy_name="Generic Write Policy",
        trigger_budget_status="BREACHING",
        action_type="RECOMMEND_GUARDRAIL_REVIEW",
        status="PROPOSED",
    )
    db_session.add(policy)
    db_session.commit()
    db_session.refresh(policy)

    headers = {"Authorization": f"Bearer {token}"}
    res = client.post(
        f"/api/v1/reliability-policies/{policy.id}/decision",
        headers=headers,
        json={"decision": "APPROVE"},
    )
    assert res.status_code == 403
    assert "Missing required permission: 'policy:write'" in res.json()["detail"]

    # Verify database state unchanged
    db_session.refresh(policy)
    assert policy.status == "PROPOSED"
    assert policy.reviewer is None


def test_generic_write_cannot_modify_guardrails(client: TestClient, db_session: Session):
    """Test 26: User with only generic 'write' permission cannot modify guardrails."""
    token, user = create_test_user(client, db_session, "gw_gr_unauth")
    org = create_test_org(db_session, "Generic Write Guardrail Org")
    assign_role_with_permissions(db_session, user, org, "generic_writer", ["write"])

    guardrail = PreventiveGuardrailRecord(
        id=f"PGR-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        rule_signature=f"sig-{uuid.uuid4().hex[:16]}",
        guardrail_name="Generic Write Guardrail",
        metric_name="http_request_duration",
        comparison_operator=">=",
        threshold_value=1200.0,
        rationale="Generic write test",
        expected_prevention_benefit="Benefit GW",
        status="PROPOSED",
    )
    db_session.add(guardrail)
    db_session.commit()
    db_session.refresh(guardrail)

    headers = {"Authorization": f"Bearer {token}"}

    # 1. Decision attempt -> 403
    res_dec = client.post(
        f"/api/v1/guardrails/{guardrail.id}/decision",
        headers=headers,
        json={"decision": "APPROVE"},
    )
    assert res_dec.status_code == 403
    assert "Missing required permission: 'guardrail:write'" in res_dec.json()["detail"]

    # 2. Activation attempt -> 403
    res_act = client.post(f"/api/v1/guardrails/{guardrail.id}/activate", headers=headers)
    assert res_act.status_code == 403
    assert "Missing required permission: 'guardrail:write'" in res_act.json()["detail"]

    # Set to ACTIVE directly in DB to test deactivation
    guardrail.status = "ACTIVE"
    db_session.commit()
    db_session.refresh(guardrail)

    # 3. Deactivation attempt -> 403
    res_deact = client.post(f"/api/v1/guardrails/{guardrail.id}/deactivate", headers=headers)
    assert res_deact.status_code == 403
    assert "Missing required permission: 'guardrail:write'" in res_deact.json()["detail"]

    # Verify database state unchanged
    db_session.refresh(guardrail)
    assert guardrail.status == "ACTIVE"
    assert guardrail.reviewer is None


def test_domain_specific_permission_grants_only_intended_operations(client: TestClient, db_session: Session):
    """Test 27: Domain-specific permission grants only its intended domain operations, denying all others."""
    token, user = create_test_user(client, db_session, "incident_only_user")
    org = create_test_org(db_session, "Domain Specific Org")
    assign_role_with_permissions(db_session, user, org, "incident_operator", ["incident:write"])

    headers = {"Authorization": f"Bearer {token}"}

    # 1. Intended operation: Mutate incident -> 200 OK
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="Domain Specific Incident",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc)
    db_session.commit()

    res_inc = client.patch(f"/api/v1/incidents/{inc.id}/status", headers=headers, json={"status": "INVESTIGATING"})
    assert res_inc.status_code == 200
    assert res_inc.json()["status"] == "INVESTIGATING"

    # 2. Unintended domain: Remediation retry -> 403
    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="PLAN-INTENDED-TEST",
        governance_request_id="GOV-INTENDED-TEST",
        status="FAILED",
        retry_count=0,
    )
    db_session.add(exec_rec)
    db_session.commit()

    res_rem = client.post(f"/api/v1/remediation/executions/{exec_rec.id}/retry", headers=headers, json={})
    assert res_rem.status_code == 403
    assert "Missing required permission: 'remediation:execute'" in res_rem.json()["detail"]

    # 3. Unintended domain: SLO creation -> 403
    res_slo = client.post(
        f"/api/v1/slos?organization_id={org.id}",
        headers=headers,
        json={"slo_name": "Unintended SLO", "slo_type": "LATENCY", "target_percentage": 99.0, "threshold_value": 300.0, "comparison_operator": "<=", "minimum_sample_count": 5},
    )
    assert res_slo.status_code == 403
    assert "Missing required permission: 'slo:write'" in res_slo.json()["detail"]

    # 4. Unintended domain: Policy decision -> 403
    policy = ReliabilityPolicyRecord(
        id=f"RLP-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        slo_id=f"SLO-{uuid.uuid4().hex[:8].upper()}",
        policy_name="Unintended Policy",
        trigger_budget_status="BREACHING",
        action_type="RECOMMEND_GUARDRAIL_REVIEW",
        status="PROPOSED",
    )
    db_session.add(policy)
    db_session.commit()

    res_pol = client.post(f"/api/v1/reliability-policies/{policy.id}/decision", headers=headers, json={"decision": "APPROVE"})
    assert res_pol.status_code == 403
    assert "Missing required permission: 'policy:write'" in res_pol.json()["detail"]

    # 5. Unintended domain: Guardrail decision -> 403
    guardrail = PreventiveGuardrailRecord(
        id=f"PGR-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        rule_signature=f"sig-{uuid.uuid4().hex[:16]}",
        guardrail_name="Unintended Guardrail",
        metric_name="http_request_duration",
        comparison_operator=">=",
        threshold_value=1200.0,
        rationale="Unintended rationale",
        expected_prevention_benefit="Benefit",
        status="PROPOSED",
    )
    db_session.add(guardrail)
    db_session.commit()

    res_gr = client.post(f"/api/v1/guardrails/{guardrail.id}/decision", headers=headers, json={"decision": "APPROVE"})
    assert res_gr.status_code == 403
    assert "Missing required permission: 'guardrail:write'" in res_gr.json()["detail"]

    # Verify unintended entities remain unchanged
    db_session.refresh(exec_rec)
    db_session.refresh(policy)
    db_session.refresh(guardrail)
    assert exec_rec.retry_count == 0
    assert exec_rec.status == "FAILED"
    assert policy.status == "PROPOSED"
    assert guardrail.status == "PROPOSED"


def test_cross_domain_permission_inheritance_denied(client: TestClient, db_session: Session):
    """Test 28: Cross-domain permission inheritance (guardrail->policy->slo) is strictly denied."""
    org = create_test_org(db_session, "Cross Domain Org")

    # Target resources in Org
    policy = ReliabilityPolicyRecord(
        id=f"RLP-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        slo_id=f"SLO-{uuid.uuid4().hex[:8].upper()}",
        policy_name="Cross Domain Policy",
        trigger_budget_status="BREACHING",
        action_type="RECOMMEND_GUARDRAIL_REVIEW",
        status="PROPOSED",
    )
    guardrail = PreventiveGuardrailRecord(
        id=f"PGR-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        rule_signature=f"sig-{uuid.uuid4().hex[:16]}",
        guardrail_name="Cross Domain Guardrail",
        metric_name="http_request_duration",
        comparison_operator=">=",
        threshold_value=1500.0,
        rationale="Cross domain rationale",
        expected_prevention_benefit="Benefit",
        status="PROPOSED",
    )
    db_session.add_all([policy, guardrail])
    db_session.commit()

    # Part A: User with ONLY slo:write cannot decide policy or guardrail
    token_slo, user_slo = create_test_user(client, db_session, "cd_slo_only")
    assign_role_with_permissions(db_session, user_slo, org, "slo_specialist", ["slo:write"])
    headers_slo = {"Authorization": f"Bearer {token_slo}"}

    res_slo_pol = client.post(f"/api/v1/reliability-policies/{policy.id}/decision", headers=headers_slo, json={"decision": "APPROVE"})
    assert res_slo_pol.status_code == 403
    assert "Missing required permission: 'policy:write'" in res_slo_pol.json()["detail"]

    res_slo_gr = client.post(f"/api/v1/guardrails/{guardrail.id}/decision", headers=headers_slo, json={"decision": "APPROVE"})
    assert res_slo_gr.status_code == 403
    assert "Missing required permission: 'guardrail:write'" in res_slo_gr.json()["detail"]

    # Part B: User with ONLY policy:write cannot create SLO or decide guardrail
    token_pol, user_pol = create_test_user(client, db_session, "cd_pol_only")
    assign_role_with_permissions(db_session, user_pol, org, "policy_specialist", ["policy:write"])
    headers_pol = {"Authorization": f"Bearer {token_pol}"}

    res_pol_slo = client.post(
        f"/api/v1/slos?organization_id={org.id}",
        headers=headers_pol,
        json={"slo_name": "Policy User SLO", "slo_type": "LATENCY", "target_percentage": 99.0, "threshold_value": 300.0, "comparison_operator": "<=", "minimum_sample_count": 5},
    )
    assert res_pol_slo.status_code == 403
    assert "Missing required permission: 'slo:write'" in res_pol_slo.json()["detail"]

    res_pol_gr = client.post(f"/api/v1/guardrails/{guardrail.id}/decision", headers=headers_pol, json={"decision": "APPROVE"})
    assert res_pol_gr.status_code == 403
    assert "Missing required permission: 'guardrail:write'" in res_pol_gr.json()["detail"]

    # Part C: User with ONLY guardrail:write cannot create SLO or decide policy
    token_gr, user_gr = create_test_user(client, db_session, "cd_gr_only")
    assign_role_with_permissions(db_session, user_gr, org, "guardrail_specialist", ["guardrail:write"])
    headers_gr = {"Authorization": f"Bearer {token_gr}"}

    res_gr_slo = client.post(
        f"/api/v1/slos?organization_id={org.id}",
        headers=headers_gr,
        json={"slo_name": "Guardrail User SLO", "slo_type": "LATENCY", "target_percentage": 99.0, "threshold_value": 300.0, "comparison_operator": "<=", "minimum_sample_count": 5},
    )
    assert res_gr_slo.status_code == 403
    assert "Missing required permission: 'slo:write'" in res_gr_slo.json()["detail"]

    res_gr_pol = client.post(f"/api/v1/reliability-policies/{policy.id}/decision", headers=headers_gr, json={"decision": "APPROVE"})
    assert res_gr_pol.status_code == 403
    assert "Missing required permission: 'policy:write'" in res_gr_pol.json()["detail"]

    # Verify database state unchanged
    db_session.refresh(policy)
    db_session.refresh(guardrail)
    assert policy.status == "PROPOSED"
    assert guardrail.status == "PROPOSED"


def test_existing_authorized_administrators_retain_full_operational_access(client: TestClient, db_session: Session, monkeypatch):
    """Test 29: Existing authorized administrator (org_admin / owner) retains full cross-domain operational access."""
    from unittest.mock import AsyncMock

    monkeypatch.setattr(
        "app.workers.remediation_worker.process_remediation_execution_closed_loop",
        AsyncMock(return_value=True),
    )
    token, user = create_test_user(client, db_session, "admin_full_access")
    org = create_test_org(db_session, "Admin Full Access Org")
    assign_role_with_permissions(db_session, user, org, "admin")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Incident status mutation
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="Admin Full Access Incident",
        severity="MEDIUM",
        status="OPEN",
    )
    db_session.add(inc)
    db_session.commit()

    res_inc = client.patch(f"/api/v1/incidents/{inc.id}/status", headers=headers, json={"status": "RESOLVED"})
    assert res_inc.status_code == 200
    assert res_inc.json()["status"] == "RESOLVED"

    # 2. Remediation retry
    plan_id = f"PLAN-{uuid.uuid4().hex[:6]}"
    gov_req = GovernanceApprovalRequest(
        id=f"GOV-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id=plan_id,
        status="APPROVED",
        sign_off_level="SRE_MANAGER",
    )
    db_session.add(gov_req)
    db_session.commit()

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id=plan_id,
        governance_request_id=gov_req.id,
        status="FAILED",
        retry_count=0,
        step_details=[
            {"order": 1, "description": "Restart service", "action": "RESTART_CONTAINER", "target": "payment-api", "status": "PENDING"}
        ],
    )
    db_session.add(exec_rec)
    db_session.commit()

    res_rem = client.post(f"/api/v1/remediation/executions/{exec_rec.id}/retry", headers=headers, json={})
    assert res_rem.status_code == 200
    assert res_rem.json()["status"] == "PENDING"

    # 3. SLO creation
    res_slo = client.post(
        f"/api/v1/slos?organization_id={org.id}",
        headers=headers,
        json={"slo_name": "Admin Full SLO", "slo_type": "LATENCY", "target_percentage": 99.9, "threshold_value": 200.0, "comparison_operator": "<=", "minimum_sample_count": 5},
    )
    assert res_slo.status_code == 201
    slo_id = res_slo.json()["id"]

    # 4. Reliability policy decision
    policy = ReliabilityPolicyRecord(
        id=f"RLP-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        slo_id=slo_id,
        policy_name="Admin Full Policy",
        trigger_budget_status="BREACHING",
        action_type="RECOMMEND_GUARDRAIL_REVIEW",
        status="PROPOSED",
    )
    db_session.add(policy)
    db_session.commit()

    res_pol = client.post(f"/api/v1/reliability-policies/{policy.id}/decision", headers=headers, json={"decision": "APPROVE"})
    assert res_pol.status_code == 200
    assert res_pol.json()["status"] == "APPROVED"

    # 5. Guardrail decision & activation
    guardrail = PreventiveGuardrailRecord(
        id=f"PGR-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        rule_signature=f"sig-{uuid.uuid4().hex[:16]}",
        guardrail_name="Admin Full Guardrail",
        metric_name="http_request_duration",
        comparison_operator=">=",
        threshold_value=1200.0,
        rationale="Admin rationale",
        expected_prevention_benefit="Benefit",
        status="PROPOSED",
    )
    db_session.add(guardrail)
    db_session.commit()

    res_gr_dec = client.post(f"/api/v1/guardrails/{guardrail.id}/decision", headers=headers, json={"decision": "APPROVE"})
    assert res_gr_dec.status_code == 200
    assert res_gr_dec.json()["status"] == "APPROVED"

    res_gr_act = client.post(f"/api/v1/guardrails/{guardrail.id}/activate", headers=headers)
    assert res_gr_act.status_code == 200
    assert res_gr_act.json()["status"] == "ACTIVE"

    # Verify all database records
    db_session.refresh(inc)
    db_session.refresh(exec_rec)
    db_session.refresh(policy)
    db_session.refresh(guardrail)
    assert inc.status == "RESOLVED"
    assert exec_rec.retry_count == 1
    assert policy.status == "APPROVED"
    assert guardrail.status == "ACTIVE"


# -----------------------------------------------------------------------------
# RG-SEC-002C: Project, Service & Service Connection Authorization Tests
# -----------------------------------------------------------------------------

from app.models.project_management import BusinessFlow, Environment, Project, Service, ServiceConnection


def test_unauthorized_project_creation_update_deletion(client: TestClient, db_session: Session):
    """Test 30: User with only read permissions cannot create, update, or delete projects."""
    token, user = create_test_user(client, db_session, "proj_viewer")
    org = create_test_org(db_session, "Project Auth Denied Org")
    assign_role_with_permissions(db_session, user, org, "viewer", ["project:read"])
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Unauthorized Creation -> 403
    res_create = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"organization_id": str(org.id), "name": "Illegal Project", "description": "Desc"},
    )
    assert res_create.status_code == 403
    assert "Missing required permission: 'project:write'" in res_create.json()["detail"]
    assert db_session.query(Project).filter(Project.organization_id == org.id).count() == 0

    # Org Admin creates project
    admin_token, admin_user = create_test_user(client, db_session, "proj_admin")
    assign_role_with_permissions(db_session, admin_user, org, "org_admin")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    res_admin_create = client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={"organization_id": str(org.id), "name": "Admin Project", "description": "Original"},
    )
    assert res_admin_create.status_code == 201
    proj_id = uuid.UUID(res_admin_create.json()["id"])

    # 2. Unauthorized Update -> 403
    res_update = client.put(
        f"/api/v1/projects/{proj_id}",
        headers=headers,
        json={"name": "Hacked Name"},
    )
    assert res_update.status_code == 403
    assert "Missing required permission: 'project:write'" in res_update.json()["detail"]
    proj_db = db_session.query(Project).filter(Project.id == proj_id).first()
    assert proj_db.name == "Admin Project"

    # 3. Unauthorized Deletion -> 403
    res_del = client.delete(f"/api/v1/projects/{proj_id}", headers=headers)
    assert res_del.status_code == 403
    assert "Missing required permission: 'project:write'" in res_del.json()["detail"]
    assert db_session.query(Project).filter(Project.id == proj_id).first() is not None


def test_authorized_project_operations(client: TestClient, db_session: Session):
    """Test 31: Authorized user with project:write permission can create, read, update, and delete projects."""
    token, user = create_test_user(client, db_session, "proj_writer")
    org = create_test_org(db_session, "Project Auth Allowed Org")
    assign_role_with_permissions(db_session, user, org, "project_manager", ["project:write", "project:read"])
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create -> 201
    res_create = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"organization_id": str(org.id), "name": "Authorized Project", "description": "Managed Project"},
    )
    assert res_create.status_code == 201
    proj_id = uuid.UUID(res_create.json()["id"])
    # Check default Dev environment created
    dev_env = db_session.query(Environment).filter(Environment.project_id == proj_id).first()
    assert dev_env is not None
    assert dev_env.name == "Development"

    # 2. List & Get -> 200
    res_list = client.get(f"/api/v1/projects?organization_id={org.id}", headers=headers)
    assert res_list.status_code == 200
    assert len(res_list.json()) >= 1

    res_get = client.get(f"/api/v1/projects/{proj_id}", headers=headers)
    assert res_get.status_code == 200
    assert res_get.json()["name"] == "Authorized Project"

    # 3. Update -> 200
    res_update = client.put(
        f"/api/v1/projects/{proj_id}",
        headers=headers,
        json={"name": "Authorized Project Renamed"},
    )
    assert res_update.status_code == 200
    assert res_update.json()["name"] == "Authorized Project Renamed"

    # 4. Delete -> 204
    res_del = client.delete(f"/api/v1/projects/{proj_id}", headers=headers)
    assert res_del.status_code == 204
    assert db_session.query(Project).filter(Project.id == proj_id).first() is None


def test_cross_tenant_project_access_denied(client: TestClient, db_session: Session):
    """Test 32: User from Tenant B cannot access, mutate, or delete Tenant A's project (404 safe IDOR)."""
    token_a, user_a = create_test_user(client, db_session, "tenant_a_user")
    org_a = create_test_org(db_session, "Tenant A Org")
    assign_role_with_permissions(db_session, user_a, org_a, "org_admin")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    res_create = client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={"organization_id": str(org_a.id), "name": "Tenant A Secret Project"},
    )
    proj_a_id = uuid.UUID(res_create.json()["id"])

    token_b, user_b = create_test_user(client, db_session, "tenant_b_user")
    org_b = create_test_org(db_session, "Tenant B Org")
    assign_role_with_permissions(db_session, user_b, org_b, "org_admin")
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Get -> 404
    res_get = client.get(f"/api/v1/projects/{proj_a_id}", headers=headers_b)
    assert res_get.status_code == 404

    # Update -> 404
    res_update = client.put(f"/api/v1/projects/{proj_a_id}", headers=headers_b, json={"name": "Hijacked"})
    assert res_update.status_code == 404
    proj_db = db_session.query(Project).filter(Project.id == proj_a_id).first()
    assert proj_db.name == "Tenant A Secret Project"

    # Delete -> 404
    res_del = client.delete(f"/api/v1/projects/{proj_a_id}", headers=headers_b)
    assert res_del.status_code == 404
    assert db_session.query(Project).filter(Project.id == proj_a_id).first() is not None

    # Cross-tenant create attempt into Org A -> 403
    res_cross_create = client.post(
        "/api/v1/projects",
        headers=headers_b,
        json={"organization_id": str(org_a.id), "name": "Foreign Injected Project"},
    )
    assert res_cross_create.status_code == 403


def test_unauthorized_service_creation_and_listing(client: TestClient, db_session: Session):
    """Test 33: Member without write permission cannot create services; member without read cannot list."""
    org = create_test_org(db_session, "Service Security Org")
    proj = Project(organization_id=org.id, name="Service Security Project")
    db_session.add(proj)
    db_session.commit()
    env = Environment(project_id=proj.id, name="Production", environment_type="PROD")
    db_session.add(env)
    db_session.commit()

    token_reader, user_reader = create_test_user(client, db_session, "svc_reader")
    assign_role_with_permissions(db_session, user_reader, org, "reader", ["service:read"])
    headers_reader = {"Authorization": f"Bearer {token_reader}"}

    # Reader cannot create service -> 403
    res_create = client.post(
        "/api/v1/services",
        headers=headers_reader,
        json={"environment_id": str(env.id), "name": "New Service", "service_type": "MICROSERVICE"},
    )
    assert res_create.status_code == 403
    assert "Missing required permission: 'service:write'" in res_create.json()["detail"]
    assert db_session.query(Service).filter(Service.environment_id == env.id).count() == 0

    # Bare member cannot list services -> 403
    token_bare, user_bare = create_test_user(client, db_session, "svc_bare")
    assign_role_with_permissions(db_session, user_bare, org, "bare_role", [])
    headers_bare = {"Authorization": f"Bearer {token_bare}"}

    res_list = client.get(f"/api/v1/services?environment_id={env.id}", headers=headers_bare)
    assert res_list.status_code == 403
    assert "Missing required permission: 'service:read'" in res_list.json()["detail"]


def test_service_creation_using_foreign_environment_denied(client: TestClient, db_session: Session):
    """Test 34: Admin from Tenant B cannot create a service in Tenant A's environment (404 safe IDOR)."""
    org_a = create_test_org(db_session, "Org A Env Host")
    proj_a = Project(organization_id=org_a.id, name="Project A Host")
    db_session.add(proj_a)
    db_session.commit()
    env_a = Environment(project_id=proj_a.id, name="Production A", environment_type="PROD")
    db_session.add(env_a)
    db_session.commit()

    token_b, user_b = create_test_user(client, db_session, "tenant_b_attacker")
    org_b = create_test_org(db_session, "Tenant B Attacker Org")
    assign_role_with_permissions(db_session, user_b, org_b, "org_admin")
    headers_b = {"Authorization": f"Bearer {token_b}"}

    res = client.post(
        "/api/v1/services",
        headers=headers_b,
        json={"environment_id": str(env_a.id), "name": "Injected Service", "service_type": "MICROSERVICE"},
    )
    assert res.status_code == 404
    assert res.json()["detail"] == "Environment not found."
    assert db_session.query(Service).filter(Service.environment_id == env_a.id).count() == 0


def test_unauthorized_service_connection_creation_and_listing(client: TestClient, db_session: Session):
    """Test 35: Member without write permission cannot create service connections; without read cannot list."""
    org = create_test_org(db_session, "Connection Security Org")
    proj = Project(organization_id=org.id, name="Conn Project")
    db_session.add(proj)
    db_session.commit()
    env = Environment(project_id=proj.id, name="Production", environment_type="PROD")
    db_session.add(env)
    db_session.commit()
    svc1 = Service(environment_id=env.id, name="Service One")
    svc2 = Service(environment_id=env.id, name="Service Two")
    flow = BusinessFlow(environment_id=env.id, name="Main Flow")
    db_session.add_all([svc1, svc2, flow])
    db_session.commit()

    token_reader, user_reader = create_test_user(client, db_session, "conn_reader")
    assign_role_with_permissions(db_session, user_reader, org, "reader", ["service:read"])
    headers_reader = {"Authorization": f"Bearer {token_reader}"}

    # Reader cannot create connection -> 403
    res_create = client.post(
        "/api/v1/service-connections",
        headers=headers_reader,
        json={
            "business_flow_id": str(flow.id),
            "source_service_id": str(svc1.id),
            "target_service_id": str(svc2.id),
            "connection_type": "HTTP",
        },
    )
    assert res_create.status_code == 403
    assert "Missing required permission: 'service:write'" in res_create.json()["detail"]
    assert db_session.query(ServiceConnection).filter(ServiceConnection.business_flow_id == flow.id).count() == 0

    # Bare member cannot list connections -> 403
    token_bare, user_bare = create_test_user(client, db_session, "conn_bare")
    assign_role_with_permissions(db_session, user_bare, org, "bare_role", [])
    headers_bare = {"Authorization": f"Bearer {token_bare}"}

    res_list = client.get(f"/api/v1/service-connections?business_flow_id={flow.id}", headers=headers_bare)
    assert res_list.status_code == 403
    assert "Missing required permission: 'service:read'" in res_list.json()["detail"]


def test_cross_tenant_source_target_service_association_denied(client: TestClient, db_session: Session):
    """Test 36: Cannot create a connection referencing a service from a different tenant -> 400."""
    org_a = create_test_org(db_session, "Conn Org A")
    proj_a = Project(organization_id=org_a.id, name="Project A")
    db_session.add(proj_a)
    db_session.commit()
    env_a = Environment(project_id=proj_a.id, name="Production A", environment_type="PROD")
    db_session.add(env_a)
    db_session.commit()
    flow_a = BusinessFlow(environment_id=env_a.id, name="Flow A")
    svc_a = Service(environment_id=env_a.id, name="Service A")
    db_session.add_all([flow_a, svc_a])
    db_session.commit()

    org_b = create_test_org(db_session, "Conn Org B")
    proj_b = Project(organization_id=org_b.id, name="Project B")
    db_session.add(proj_b)
    db_session.commit()
    env_b = Environment(project_id=proj_b.id, name="Production B", environment_type="PROD")
    db_session.add(env_b)
    db_session.commit()
    svc_b = Service(environment_id=env_b.id, name="Service B")
    db_session.add(svc_b)
    db_session.commit()

    token_a, user_a = create_test_user(client, db_session, "conn_user_a")
    assign_role_with_permissions(db_session, user_a, org_a, "org_admin")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    res = client.post(
        "/api/v1/service-connections",
        headers=headers_a,
        json={
            "business_flow_id": str(flow_a.id),
            "source_service_id": str(svc_a.id),
            "target_service_id": str(svc_b.id),
            "connection_type": "HTTP",
        },
    )
    assert res.status_code == 400
    assert "Services in connection must belong to the same environment and organization" in res.json()["detail"]
    assert db_session.query(ServiceConnection).count() == 0


def test_different_environment_service_association_denied(client: TestClient, db_session: Session):
    """Test 37: Cannot associate services from two different environments even within the same tenant -> 400."""
    org = create_test_org(db_session, "Multi Env Org")
    proj = Project(organization_id=org.id, name="Multi Env Project")
    db_session.add(proj)
    db_session.commit()
    env_prod = Environment(project_id=proj.id, name="Production", environment_type="PROD")
    env_stage = Environment(project_id=proj.id, name="Staging", environment_type="STAGING")
    db_session.add_all([env_prod, env_stage])
    db_session.commit()

    flow_prod = BusinessFlow(environment_id=env_prod.id, name="Prod Flow")
    svc_prod = Service(environment_id=env_prod.id, name="Prod Service")
    svc_stage = Service(environment_id=env_stage.id, name="Stage Service")
    db_session.add_all([flow_prod, svc_prod, svc_stage])
    db_session.commit()

    token, user = create_test_user(client, db_session, "multi_env_admin")
    assign_role_with_permissions(db_session, user, org, "org_admin")
    headers = {"Authorization": f"Bearer {token}"}

    res = client.post(
        "/api/v1/service-connections",
        headers=headers,
        json={
            "business_flow_id": str(flow_prod.id),
            "source_service_id": str(svc_prod.id),
            "target_service_id": str(svc_stage.id),
            "connection_type": "HTTP",
        },
    )
    assert res.status_code == 400
    assert "Services in connection must belong to the same environment and organization" in res.json()["detail"]
    assert db_session.query(ServiceConnection).count() == 0


def test_legitimate_same_tenant_service_and_connection_workflows(client: TestClient, db_session: Session):
    """Test 38: Authorized user can create services, list them, and create/list service connections -> 201/200."""
    org = create_test_org(db_session, "Legit Service Org")
    proj = Project(organization_id=org.id, name="Legit Project")
    db_session.add(proj)
    db_session.commit()
    env = Environment(project_id=proj.id, name="Production", environment_type="PROD")
    db_session.add(env)
    db_session.commit()
    flow = BusinessFlow(environment_id=env.id, name="Legit Flow")
    db_session.add(flow)
    db_session.commit()

    token, user = create_test_user(client, db_session, "legit_dev")
    assign_role_with_permissions(db_session, user, org, "service_dev", ["service:write", "service:read"])
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create two services
    res_s1 = client.post(
        "/api/v1/services",
        headers=headers,
        json={"environment_id": str(env.id), "name": "Frontend Svc", "service_type": "MICROSERVICE"},
    )
    assert res_s1.status_code == 201
    s1_id = res_s1.json()["id"]

    res_s2 = client.post(
        "/api/v1/services",
        headers=headers,
        json={"environment_id": str(env.id), "name": "Backend Svc", "service_type": "MICROSERVICE"},
    )
    assert res_s2.status_code == 201
    s2_id = res_s2.json()["id"]

    # 2. List services
    res_list_svc = client.get(f"/api/v1/services?environment_id={env.id}", headers=headers)
    assert res_list_svc.status_code == 200
    assert len(res_list_svc.json()) == 2

    # 3. Create connection
    res_conn = client.post(
        "/api/v1/service-connections",
        headers=headers,
        json={
            "business_flow_id": str(flow.id),
            "source_service_id": s1_id,
            "target_service_id": s2_id,
            "connection_type": "HTTP",
            "max_latency_ms": 250,
        },
    )
    assert res_conn.status_code == 201
    assert res_conn.json()["connection_type"] == "HTTP"

    # 4. List connections
    res_list_conn = client.get(f"/api/v1/service-connections?business_flow_id={flow.id}", headers=headers)
    assert res_list_conn.status_code == 200
    assert len(res_list_conn.json()) == 1


def test_multi_organization_selection_enforcement(client: TestClient, db_session: Session):
    """Test 39: Multi-org user must explicitly supply authorized organization_id; foreign org denied with 403."""
    org1 = create_test_org(db_session, "Multi Org One")
    org2 = create_test_org(db_session, "Multi Org Two")
    org3_foreign = create_test_org(db_session, "Multi Org Foreign")

    token, user = create_test_user(client, db_session, "multi_org_user")
    assign_role_with_permissions(db_session, user, org1, "org_admin")
    assign_role_with_permissions(db_session, user, org2, "org_admin")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create in Org 1
    res_o1 = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"organization_id": str(org1.id), "name": "Org 1 Project"},
    )
    assert res_o1.status_code == 201
    assert res_o1.json()["organization_id"] == str(org1.id)

    # 2. Create in Org 2
    res_o2 = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"organization_id": str(org2.id), "name": "Org 2 Project"},
    )
    assert res_o2.status_code == 201
    assert res_o2.json()["organization_id"] == str(org2.id)

    # 3. Create in Org 3 (unauthorized) -> 403
    res_o3 = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"organization_id": str(org3_foreign.id), "name": "Illegal Org 3 Project"},
    )
    assert res_o3.status_code == 403
    assert f"Not authorized for requested organization '{org3_foreign.id}'" in res_o3.json()["detail"]


def test_superuser_behavior_and_ownership_preservation(client: TestClient, db_session: Session):
    """Test 40: Superuser has global access, but topology ownership integrity is preserved (cannot cross-link)."""
    org_a = create_test_org(db_session, "Super Org A")
    proj_a = Project(organization_id=org_a.id, name="Super Project A")
    db_session.add(proj_a)
    db_session.commit()
    env_a = Environment(project_id=proj_a.id, name="Prod A", environment_type="PROD")
    db_session.add(env_a)
    db_session.commit()
    flow_a = BusinessFlow(environment_id=env_a.id, name="Super Flow A")
    svc_a = Service(environment_id=env_a.id, name="Super Service A")
    db_session.add_all([flow_a, svc_a])
    db_session.commit()

    org_b = create_test_org(db_session, "Super Org B")
    proj_b = Project(organization_id=org_b.id, name="Super Project B")
    db_session.add(proj_b)
    db_session.commit()
    env_b = Environment(project_id=proj_b.id, name="Prod B", environment_type="PROD")
    db_session.add(env_b)
    db_session.commit()
    svc_b = Service(environment_id=env_b.id, name="Super Service B")
    db_session.add(svc_b)
    db_session.commit()

    # Superuser has break-glass access
    token_su, user_su = create_test_user(client, db_session, "global_su", is_superuser=True)
    headers_su = {"Authorization": f"Bearer {token_su}"}

    # 1. Superuser can list projects in Org A without explicit membership
    res_list = client.get(f"/api/v1/projects?organization_id={org_a.id}", headers=headers_su)
    assert res_list.status_code == 200
    assert len(res_list.json()) >= 1

    # 2. Superuser can create project in Org A without explicit membership
    res_create = client.post(
        "/api/v1/projects",
        headers=headers_su,
        json={"organization_id": str(org_a.id), "name": "Superuser Project"},
    )
    assert res_create.status_code == 201

    # 3. Superuser CANNOT violate topology integrity by linking Org A flow to Org B service -> 400
    res_cross = client.post(
        "/api/v1/service-connections",
        headers=headers_su,
        json={
            "business_flow_id": str(flow_a.id),
            "source_service_id": str(svc_a.id),
            "target_service_id": str(svc_b.id),
            "connection_type": "HTTP",
        },
    )
    assert res_cross.status_code == 400
    assert "Services in connection must belong to the same environment and organization" in res_cross.json()["detail"]
    assert db_session.query(ServiceConnection).count() == 0


def test_intra_tenant_user_without_read_permission_denied_project_read(client: TestClient, db_session: Session):
    """Test 41: Intra-tenant user with empty permission set ([]) is denied project listing and detail retrieval."""
    org = create_test_org(db_session, "Project Read Denied Org")
    proj = Project(organization_id=org.id, name="Existing Project", description="Target Project")
    db_session.add(proj)
    db_session.commit()
    db_session.refresh(proj)

    token, user = create_test_user(client, db_session, "proj_no_read")
    assign_role_with_permissions(db_session, user, org, "bare_role", [])
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Listing denied -> 403
    res_list = client.get(f"/api/v1/projects?organization_id={org.id}", headers=headers)
    assert res_list.status_code == 403
    assert "Missing required permission: 'project:read'" in res_list.json()["detail"]

    # 2. Detail retrieval denied -> 403
    res_get = client.get(f"/api/v1/projects/{proj.id}", headers=headers)
    assert res_get.status_code == 403
    assert "Missing required permission: 'project:read'" in res_get.json()["detail"]


def test_service_only_permission_cannot_mutate_projects(client: TestClient, db_session: Session):
    """Test 42: User with only service:write permission cannot create or update projects."""
    org = create_test_org(db_session, "Service Only Boundary Org")
    proj = Project(organization_id=org.id, name="Original Project Name", description="Protected")
    db_session.add(proj)
    db_session.commit()
    db_session.refresh(proj)

    token, user = create_test_user(client, db_session, "svc_writer_only")
    assign_role_with_permissions(db_session, user, org, "service_writer", ["service:write"])
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Project creation denied -> 403
    res_create = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"organization_id": str(org.id), "name": "Illegal Project Attempt"},
    )
    assert res_create.status_code == 403
    assert "Missing required permission: 'project:write'" in res_create.json()["detail"]

    # 2. Project update denied -> 403
    res_update = client.put(
        f"/api/v1/projects/{proj.id}",
        headers=headers,
        json={"name": "Mutated Project Name"},
    )
    assert res_update.status_code == 403
    assert "Missing required permission: 'project:write'" in res_update.json()["detail"]

    # 3. Confirm database records remain unchanged
    assert db_session.query(Project).filter(Project.organization_id == org.id, Project.name == "Illegal Project Attempt").count() == 0
    db_session.refresh(proj)
    assert proj.name == "Original Project Name"


def test_project_to_service_downward_permission_inheritance(client: TestClient, db_session: Session):
    """Test 43: User with only project:write permission can successfully register services via downward inheritance."""
    org = create_test_org(db_session, "Downward Inherit Org")
    proj = Project(organization_id=org.id, name="Parent Project")
    db_session.add(proj)
    db_session.commit()
    env = Environment(project_id=proj.id, name="Production", environment_type="PROD")
    db_session.add(env)
    db_session.commit()
    db_session.refresh(env)

    token, user = create_test_user(client, db_session, "proj_writer_only")
    assign_role_with_permissions(db_session, user, org, "project_lead", ["project:write"])
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Register service -> 201 Created
    res_svc = client.post(
        "/api/v1/services",
        headers=headers,
        json={
            "environment_id": str(env.id),
            "name": "Inherited Service",
            "service_type": "MICROSERVICE",
        },
    )
    assert res_svc.status_code == 201
    svc_data = res_svc.json()
    assert svc_data["name"] == "Inherited Service"
    assert svc_data["environment_id"] == str(env.id)

    # 2. Confirm service in database belongs to expected environment and organization
    svc_id = uuid.UUID(svc_data["id"])
    svc_db = db_session.query(Service).filter(Service.id == svc_id).first()
    assert svc_db is not None
    assert svc_db.environment_id == env.id

    env_db = db_session.query(Environment).filter(Environment.id == svc_db.environment_id).first()
    proj_db = db_session.query(Project).filter(Project.id == env_db.project_id).first()
    assert proj_db.organization_id == org.id


# -----------------------------------------------------------------------------
# RG-SEC-002D: AI Operation Authorization Hardening Tests
# -----------------------------------------------------------------------------
from unittest.mock import AsyncMock, MagicMock
from app.models.incident import IncidentRecord


def test_rg_sec_002d_ordinary_member_cannot_trigger_ai_diagnostics(client: TestClient, db_session: Session, monkeypatch):
    """Test 44: Ordinary member with no relevant permission cannot trigger AI diagnostics (403)."""
    mock_analyze = MagicMock()
    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.ai_reasoning_engine.AIReasoningEngineService.analyze_root_cause", mock_analyze)
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    org = create_test_org(db_session, "AI Sec Noperm Org")
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="AI Sec Test Incident",
        service_name="payment-gateway",
        status="OPEN",
        severity="HIGH",
    )
    db_session.add(inc)
    db_session.commit()

    token, user = create_test_user(client, db_session, "ai_noperm_member")
    assign_role_with_permissions(db_session, user, org, "bare_role", [])
    headers = {"Authorization": f"Bearer {token}"}

    res = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers,
        json={"incident_id": inc.id, "service_name": "payment-gateway"},
    )
    assert res.status_code == 403
    assert "Missing required permission: 'incident:write'" in res.json()["detail"]
    assert mock_analyze.call_count == 0
    assert mock_pub.call_count == 0


def test_rg_sec_002d_ordinary_member_cannot_trigger_remediation_planning(client: TestClient, db_session: Session, monkeypatch):
    """Test 45: Ordinary member with no relevant permission cannot trigger remediation planning (403)."""
    mock_plan = MagicMock()
    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.remediation_planner.RemediationPlannerService.generate_remediation_plan", mock_plan)
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    org = create_test_org(db_session, "AI Plan Noperm Org")
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="AI Plan Test Incident",
        service_name="payment-gateway",
        status="OPEN",
        severity="HIGH",
    )
    db_session.add(inc)
    db_session.commit()

    token, user = create_test_user(client, db_session, "ai_plan_noperm")
    assign_role_with_permissions(db_session, user, org, "bare_role", [])
    headers = {"Authorization": f"Bearer {token}"}

    res = client.post(
        "/api/v1/ai/remediation/plan",
        headers=headers,
        json={"incident_id": inc.id},
    )
    assert res.status_code == 403
    assert "Missing required permission: 'remediation:execute'" in res.json()["detail"]
    assert mock_plan.call_count == 0
    assert mock_pub.call_count == 0


def test_rg_sec_002d_authorized_operational_users_can_trigger_ai_operations(client: TestClient, db_session: Session, monkeypatch):
    """Test 46: Authorized operational users with specific domain permissions can trigger intended AI operations."""
    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    org = create_test_org(db_session, "AI Operational Allowed Org")
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="AI Operational Incident",
        service_name="payment-gateway",
        status="OPEN",
        severity="HIGH",
    )
    db_session.add(inc)
    db_session.commit()

    # Part A: User with incident:write can trigger AI diagnostics
    token_diag, user_diag = create_test_user(client, db_session, "ai_diag_op")
    assign_role_with_permissions(db_session, user_diag, org, "incident_operator", ["incident:write"])
    headers_diag = {"Authorization": f"Bearer {token_diag}"}

    res_diag = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers_diag,
        json={"incident_id": inc.id, "service_name": "payment-gateway"},
    )
    assert res_diag.status_code == 200
    assert res_diag.json()["incident_id"] == inc.id
    assert mock_pub.called
    mock_pub.reset_mock()

    # Part B: User with remediation:execute can trigger remediation planning
    token_plan, user_plan = create_test_user(client, db_session, "ai_plan_op")
    assign_role_with_permissions(db_session, user_plan, org, "remediation_operator", ["remediation:execute"])
    headers_plan = {"Authorization": f"Bearer {token_plan}"}

    res_plan = client.post(
        "/api/v1/ai/remediation/plan",
        headers=headers_plan,
        json={"incident_id": inc.id},
    )
    assert res_plan.status_code == 200
    assert res_plan.json()["incident_id"] == inc.id
    assert mock_pub.called


def test_rg_sec_002d_read_only_and_cross_domain_permissions_denied_ai_operations(client: TestClient, db_session: Session, monkeypatch):
    """Test 47: Read-only permissions and unaligned operational permissions do not grant operational AI actions."""
    mock_analyze = MagicMock()
    mock_plan = MagicMock()
    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.ai_reasoning_engine.AIReasoningEngineService.analyze_root_cause", mock_analyze)
    monkeypatch.setattr("app.services.remediation_planner.RemediationPlannerService.generate_remediation_plan", mock_plan)
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    org = create_test_org(db_session, "AI ReadOnly Denied Org")
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="AI ReadOnly Incident",
        service_name="payment-gateway",
        status="OPEN",
        severity="HIGH",
    )
    db_session.add(inc)
    db_session.commit()

    # 1. Read-only user cannot trigger AI diagnostics or planning
    token_ro, user_ro = create_test_user(client, db_session, "ai_ro_user")
    assign_role_with_permissions(db_session, user_ro, org, "read_only_viewer", ["incident:read", "remediation:read", "read"])
    headers_ro = {"Authorization": f"Bearer {token_ro}"}

    res_ro_diag = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers_ro,
        json={"incident_id": inc.id, "service_name": "payment-gateway"},
    )
    assert res_ro_diag.status_code == 403
    assert "Missing required permission: 'incident:write'" in res_ro_diag.json()["detail"]

    res_ro_plan = client.post(
        "/api/v1/ai/remediation/plan",
        headers=headers_ro,
        json={"incident_id": inc.id},
    )
    assert res_ro_plan.status_code == 403
    assert "Missing required permission: 'remediation:execute'" in res_ro_plan.json()["detail"]

    # 2. Cross-domain: incident:write user CANNOT trigger remediation planning
    token_inc, user_inc = create_test_user(client, db_session, "ai_inc_only")
    assign_role_with_permissions(db_session, user_inc, org, "incident_only", ["incident:write"])
    headers_inc = {"Authorization": f"Bearer {token_inc}"}

    res_cross_plan = client.post(
        "/api/v1/ai/remediation/plan",
        headers=headers_inc,
        json={"incident_id": inc.id},
    )
    assert res_cross_plan.status_code == 403
    assert "Missing required permission: 'remediation:execute'" in res_cross_plan.json()["detail"]

    # 3. Cross-domain: remediation:execute user CANNOT trigger AI diagnostics
    token_rem, user_rem = create_test_user(client, db_session, "ai_rem_only")
    assign_role_with_permissions(db_session, user_rem, org, "remediation_only", ["remediation:execute"])
    headers_rem = {"Authorization": f"Bearer {token_rem}"}

    res_cross_diag = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers_rem,
        json={"incident_id": inc.id, "service_name": "payment-gateway"},
    )
    assert res_cross_diag.status_code == 403
    assert "Missing required permission: 'incident:write'" in res_cross_diag.json()["detail"]

    assert mock_analyze.call_count == 0
    assert mock_plan.call_count == 0
    assert mock_pub.call_count == 0


def test_rg_sec_002d_foreign_tenant_incident_inaccessible_without_disclosure(client: TestClient, db_session: Session, monkeypatch):
    """Test 48: Foreign-tenant incidents return 404 without leaking existence or executing AI processing."""
    mock_analyze = MagicMock()
    mock_plan = MagicMock()
    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.ai_reasoning_engine.AIReasoningEngineService.analyze_root_cause", mock_analyze)
    monkeypatch.setattr("app.services.remediation_planner.RemediationPlannerService.generate_remediation_plan", mock_plan)
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    org_a = create_test_org(db_session, "Tenant A Private AI Org")
    inc_a = IncidentRecord(
        id=f"INC-PRIVATE-A-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        title="Tenant A Confidential Incident",
        service_name="payment-gateway",
        status="OPEN",
        severity="CRITICAL",
    )
    db_session.add(inc_a)
    db_session.commit()

    org_b = create_test_org(db_session, "Tenant B Caller AI Org")
    token_b, user_b = create_test_user(client, db_session, "tenant_b_operator")
    assign_role_with_permissions(db_session, user_b, org_b, "operator", ["incident:write", "remediation:execute"])
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Foreign incident diagnostics -> 404
    res_diag = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers_b,
        json={"incident_id": inc_a.id, "service_name": "payment-gateway"},
    )
    assert res_diag.status_code == 404
    assert res_diag.json()["detail"] == f"Incident '{inc_a.id}' not found."

    # Foreign incident remediation planning -> 404
    res_plan = client.post(
        "/api/v1/ai/remediation/plan",
        headers=headers_b,
        json={"incident_id": inc_a.id},
    )
    assert res_plan.status_code == 404
    assert res_plan.json()["detail"] == f"Incident '{inc_a.id}' not found."

    assert mock_analyze.call_count == 0
    assert mock_plan.call_count == 0
    assert mock_pub.call_count == 0


def test_rg_sec_002d_superuser_ai_access_preserved(client: TestClient, db_session: Session, monkeypatch):
    """Test 49: Superuser retains global administrative break-glass access to AI diagnostics and planning."""
    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    org = create_test_org(db_session, "Superuser AI Org")
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        title="Superuser Target Incident",
        service_name="payment-gateway",
        status="OPEN",
        severity="HIGH",
    )
    db_session.add(inc)
    db_session.commit()

    token_su, user_su = create_test_user(client, db_session, "global_su_ai", is_superuser=True)
    headers_su = {"Authorization": f"Bearer {token_su}"}

    res_diag = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers_su,
        json={"incident_id": inc.id, "service_name": "payment-gateway"},
    )
    assert res_diag.status_code == 200
    assert res_diag.json()["incident_id"] == inc.id

    res_plan = client.post(
        "/api/v1/ai/remediation/plan",
        headers=headers_su,
        json={"incident_id": inc.id},
    )
    assert res_plan.status_code == 200
    assert res_plan.json()["incident_id"] == inc.id


def test_rg_sec_002d_multi_organization_user_scoping(client: TestClient, db_session: Session, monkeypatch):
    """Test 50: Multi-organization user is properly scoped and permission-checked per active organization."""
    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    org_write = create_test_org(db_session, "Multi Org Writer")
    org_read = create_test_org(db_session, "Multi Org Reader")
    org_foreign = create_test_org(db_session, "Multi Org Foreign Unjoined")

    inc_write = IncidentRecord(
        id=f"INC-W-{uuid.uuid4().hex[:6]}",
        organization_id=org_write.id,
        title="Writer Incident",
        service_name="payment-gateway",
        status="OPEN",
        severity="HIGH",
    )
    inc_read = IncidentRecord(
        id=f"INC-R-{uuid.uuid4().hex[:6]}",
        organization_id=org_read.id,
        title="Reader Incident",
        service_name="payment-gateway",
        status="OPEN",
        severity="HIGH",
    )
    db_session.add_all([inc_write, inc_read])
    db_session.commit()

    token, user = create_test_user(client, db_session, "multi_ai_user")
    assign_role_with_permissions(db_session, user, org_write, "writer_role", ["incident:write", "remediation:execute"])
    assign_role_with_permissions(db_session, user, org_read, "reader_role", ["incident:read", "remediation:read"])
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Accessing Org Write incident with explicit organization_id -> 200 OK
    res_w = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers,
        json={"incident_id": inc_write.id, "service_name": "payment-gateway", "organization_id": str(org_write.id)},
    )
    assert res_w.status_code == 200

    # 2. Accessing Org Read incident with explicit organization_id -> 403 Forbidden (missing incident:write)
    res_r = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers,
        json={"incident_id": inc_read.id, "service_name": "payment-gateway", "organization_id": str(org_read.id)},
    )
    assert res_r.status_code == 403
    assert "Missing required permission: 'incident:write'" in res_r.json()["detail"]

    # 3. Accessing with foreign unjoined organization_id -> 403 Forbidden
    res_f = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers,
        json={"incident_id": inc_write.id, "organization_id": str(org_foreign.id)},
    )
    assert res_f.status_code == 403
    assert f"Not authorized for requested organization '{org_foreign.id}'" in res_f.json()["detail"]


def test_rg_sec_002d_verify_endpoints_enforce_service_permission_and_isolation(client: TestClient, db_session: Session):
    """Test 51: AI verification endpoints require service-canonical organization permissions and reject unauthorized members."""
    org = create_test_org(db_session, "Verify Endpoint Security Org")
    proj = Project(organization_id=org.id, name="Verify Endpoint Project")
    db_session.add(proj)
    db_session.commit()
    env = Environment(project_id=proj.id, name="Production", environment_type="PROD")
    db_session.add(env)
    db_session.commit()
    svc = Service(environment_id=env.id, name="Verify Service", service_type="MICROSERVICE")
    db_session.add(svc)
    db_session.commit()
    db_session.refresh(svc)

    # Bare member without permissions -> 403
    token_bare, user_bare = create_test_user(client, db_session, "verify_bare_user")
    assign_role_with_permissions(db_session, user_bare, org, "bare_role", [])
    headers_bare = {"Authorization": f"Bearer {token_bare}"}

    res_ctx = client.post("/api/v1/ai/context/verify", headers=headers_bare, json={"service_id": str(svc.id)})
    assert res_ctx.status_code == 403
    assert "Missing required permission: 'incident:write'" in res_ctx.json()["detail"]

    res_rsn = client.post("/api/v1/ai/reasoning/verify", headers=headers_bare, json={"service_id": str(svc.id)})
    assert res_rsn.status_code == 403
    assert "Missing required permission: 'incident:write'" in res_rsn.json()["detail"]

    res_rem = client.post("/api/v1/ai/remediation/verify", headers=headers_bare, json={"service_id": str(svc.id)})
    assert res_rem.status_code == 403
    assert "Missing required permission: 'remediation:execute'" in res_rem.json()["detail"]

    res_rep = client.post("/api/v1/ai/report/verify", headers=headers_bare, json={"service_id": str(svc.id)})
    assert res_rep.status_code == 403
    assert "Missing required permission: 'incident:write'" in res_rep.json()["detail"]

    # Foreign tenant caller attempting verification on this service -> 404
    org_other = create_test_org(db_session, "Other Tenant Org")
    token_other, user_other = create_test_user(client, db_session, "other_tenant_user")
    assign_role_with_permissions(db_session, user_other, org_other, "org_admin")
    headers_other = {"Authorization": f"Bearer {token_other}"}

    res_foreign = client.post("/api/v1/ai/context/verify", headers=headers_other, json={"service_id": str(svc.id)})
    assert res_foreign.status_code == 404
    assert f"Service '{svc.id}' not found in database." in res_foreign.json()["detail"]


# -----------------------------------------------------------------------------
# RG-SEC-002E: Explicit Organization Selection Hardening Tests
# -----------------------------------------------------------------------------
from app.models.slo import ErrorBudgetEvaluationRecord, ReliabilityPolicyRecord, SLODefinitionRecord
from app.models.post_mortem import GuardrailEvaluationRecord, PostMortemRecord, PreventiveGuardrailRecord
from app.models.project_management import BusinessFlow, Environment, Project, Service
from app.models.telemetry import TelemetryEvent, TelemetrySource


def make_single_org_user(db: Session, user: User, org: Organization, role_code: str, permissions: list[str]):
    """Ensure user belongs exclusively to exactly one organization."""
    db.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).delete()
    db.commit()
    db.refresh(user)
    assign_role_with_permissions(db, user, org, role_code, permissions)
    db.refresh(user)


def make_multi_org_user(db: Session, user: User, orgs_and_perms: list):
    """Ensure user belongs to specified multiple organizations."""
    db.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).delete()
    db.commit()
    db.refresh(user)
    for org, role_code, perms in orgs_and_perms:
        assign_role_with_permissions(db, user, org, role_code, perms)
    db.refresh(user)


def test_rg_sec_002e_slo_explicit_organization_selection_and_isolation(client: TestClient, db_session: Session):
    """Test 52: SLO endpoints enforce explicit organization selection, resource-derived ownership, and tenant boundaries."""
    org_1 = create_test_org(db_session, "SLO Explicit Org 1")
    org_2 = create_test_org(db_session, "SLO Explicit Org 2")
    org_foreign = create_test_org(db_session, "SLO Foreign Org")

    # Seed SLO in Org 1 and Org 2
    slo_1 = SLODefinitionRecord(
        id=f"SLO-1-{uuid.uuid4().hex[:6]}",
        organization_id=org_1.id,
        slo_name="Org 1 Latency SLO",
        slo_type="LATENCY",
        target_percentage=99.0,
        threshold_value=200.0,
        comparison_operator="<=",
        minimum_sample_count=5,
        status="HEALTHY",
    )
    slo_2 = SLODefinitionRecord(
        id=f"SLO-2-{uuid.uuid4().hex[:6]}",
        organization_id=org_2.id,
        slo_name="Org 2 Availability SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.9,
        threshold_value=99.9,
        comparison_operator=">=",
        minimum_sample_count=5,
        status="HEALTHY",
    )
    db_session.add_all([slo_1, slo_2])
    db_session.commit()

    # User in single organization (Org 1)
    token_single, user_single = create_test_user(client, db_session, "slo_single_user")
    make_single_org_user(db_session, user_single, org_1, "member", ["slo:read", "slo:write"])
    headers_single = {"Authorization": f"Bearer {token_single}"}

    # 1. Single-org user with omitted organization_id -> 200 OK (unambiguous)
    res_single = client.get("/api/v1/slos", headers=headers_single)
    assert res_single.status_code == 200
    assert len(res_single.json()) == 1
    assert res_single.json()[0]["id"] == slo_1.id

    # User in multiple organizations (Org 1 and Org 2)
    token_multi, user_multi = create_test_user(client, db_session, "slo_multi_user")
    make_multi_org_user(
        db_session,
        user_multi,
        [
            (org_1, "member_1", ["slo:read", "slo:write"]),
            (org_2, "member_2", ["slo:read", "slo:write"]),
        ],
    )
    headers_multi = {"Authorization": f"Bearer {token_multi}"}

    # 2. Multi-org user with omitted organization_id where selection is ambiguous -> 403 Forbidden
    res_multi_ambiguous = client.get("/api/v1/slos", headers=headers_multi)
    assert res_multi_ambiguous.status_code == 403
    assert "organization_id is required when user belongs to multiple organizations." in res_multi_ambiguous.json()["detail"]

    # 3. Multi-org user with explicit authorized organization_id -> 200 OK
    res_multi_explicit_1 = client.get(f"/api/v1/slos?organization_id={org_1.id}", headers=headers_multi)
    assert res_multi_explicit_1.status_code == 200
    assert len(res_multi_explicit_1.json()) == 1
    assert res_multi_explicit_1.json()[0]["id"] == slo_1.id

    res_multi_explicit_2 = client.get(f"/api/v1/slos?organization_id={org_2.id}", headers=headers_multi)
    assert res_multi_explicit_2.status_code == 200
    assert len(res_multi_explicit_2.json()) == 1
    assert res_multi_explicit_2.json()[0]["id"] == slo_2.id

    # 4. Explicit unauthorized organization_id -> 403 Forbidden
    res_unauth = client.get(f"/api/v1/slos?organization_id={org_foreign.id}", headers=headers_multi)
    assert res_unauth.status_code == 403
    assert f"Not authorized for requested organization '{org_foreign.id}'." in res_unauth.json()["detail"]

    # 5. Resource-derived organization selection: GET /slos/{slo_id} with omitted organization_id
    # Multi-org user requests slo_2 (in Org 2) without specifying organization_id -> resolves from resource
    res_get_slo_2 = client.get(f"/api/v1/slos/{slo_2.id}", headers=headers_multi)
    assert res_get_slo_2.status_code == 200
    assert res_get_slo_2.json()["id"] == slo_2.id
    assert res_get_slo_2.json()["organization_id"] == str(org_2.id)

    # 6. Foreign-tenant resource access: single-org user (Org 1 only) requests slo_2 (in Org 2) -> 404 Not Found
    res_foreign_slo = client.get(f"/api/v1/slos/{slo_2.id}", headers=headers_single)
    assert res_foreign_slo.status_code == 404
    assert f"SLO definition '{slo_2.id}' not found." in res_foreign_slo.json()["detail"]

    # 7. Resource-derived evaluations: GET /slos/{slo_id}/evaluations with omitted organization_id
    res_evals_2 = client.get(f"/api/v1/slos/{slo_2.id}/evaluations", headers=headers_multi)
    assert res_evals_2.status_code == 200

    # Foreign tenant evaluations request -> 404 Not Found
    res_evals_foreign = client.get(f"/api/v1/slos/{slo_2.id}/evaluations", headers=headers_single)
    assert res_evals_foreign.status_code == 404
    assert f"SLO definition '{slo_2.id}' not found." in res_evals_foreign.json()["detail"]

    # 8. Superuser behavior and explicit tenant boundaries
    token_su, user_su = create_test_user(client, db_session, "slo_su", is_superuser=True)
    headers_su = {"Authorization": f"Bearer {token_su}"}

    # Superuser listing with omitted organization_id -> 403 (requires explicit tenant selection)
    res_su_ambiguous = client.get("/api/v1/slos", headers=headers_su)
    assert res_su_ambiguous.status_code == 403

    # Superuser listing with explicit organization_id -> 200 OK
    res_su_org_1 = client.get(f"/api/v1/slos?organization_id={org_1.id}", headers=headers_su)
    assert res_su_org_1.status_code == 200
    assert len(res_su_org_1.json()) == 1


def test_rg_sec_002e_post_mortem_and_guardrails_explicit_organization_selection(client: TestClient, db_session: Session):
    """Test 53: Post-mortem and guardrails enforce explicit organization selection, resource ownership, and foreign rejection."""
    org_a = create_test_org(db_session, "PM Org A")
    org_b = create_test_org(db_session, "PM Org B")
    org_foreign = create_test_org(db_session, "PM Org Foreign")

    # Incidents in Org A and Org B
    inc_a = IncidentRecord(
        id=f"INC-PM-A-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        title="Incident A for PostMortem",
        service_name="payment-service",
        status="RESOLVED",
        severity="HIGH",
    )
    inc_b = IncidentRecord(
        id=f"INC-PM-B-{uuid.uuid4().hex[:6]}",
        organization_id=org_b.id,
        title="Incident B for PostMortem",
        service_name="billing-service",
        status="RESOLVED",
        severity="CRITICAL",
    )
    db_session.add_all([inc_a, inc_b])
    db_session.commit()

    # User in single organization (Org A)
    token_single, user_single = create_test_user(client, db_session, "pm_single_user")
    make_single_org_user(db_session, user_single, org_a, "member_a", ["org:read", "org:write"])
    headers_single = {"Authorization": f"Bearer {token_single}"}

    # User in multi organization (Org A and Org B)
    token_multi, user_multi = create_test_user(client, db_session, "pm_multi_user")
    make_multi_org_user(
        db_session,
        user_multi,
        [
            (org_a, "member_a", ["org:read", "org:write"]),
            (org_b, "member_b", ["org:read", "org:write"]),
        ],
    )
    headers_multi = {"Authorization": f"Bearer {token_multi}"}

    # 1. Post-mortem generation: Multi-org user generates PM for inc_b with omitted organization_id
    # Resource-derived ownership resolves canonical organization as Org B
    res_gen_b = client.post(f"/api/v1/incidents/{inc_b.id}/post-mortem", headers=headers_multi)
    assert res_gen_b.status_code == 201
    assert res_gen_b.json()["incident_id"] == inc_b.id
    assert res_gen_b.json()["organization_id"] == str(org_b.id)

    # Confirm post-mortem record in DB is strictly in Org B
    pm_rec_b = db_session.query(PostMortemRecord).filter(PostMortemRecord.incident_id == inc_b.id).first()
    assert pm_rec_b is not None
    assert pm_rec_b.organization_id == org_b.id

    # 2. Foreign-tenant incident post-mortem generation -> 404 Not Found without disclosing existence
    res_foreign_gen = client.post(f"/api/v1/incidents/{inc_b.id}/post-mortem", headers=headers_single)
    assert res_foreign_gen.status_code == 404
    assert f"Incident '{inc_b.id}' not found." in res_foreign_gen.json()["detail"]

    # 3. Explicit unauthorized organization_id on generation -> 403 Forbidden
    res_unauth_gen = client.post(f"/api/v1/incidents/{inc_b.id}/post-mortem?organization_id={org_foreign.id}", headers=headers_multi)
    assert res_unauth_gen.status_code == 403
    assert f"Not authorized for requested organization '{org_foreign.id}'." in res_unauth_gen.json()["detail"]

    # 4. Post-mortem retrieval: GET /incidents/{incident_id}/post-mortem with omitted organization_id
    # Multi-org user retrieves inc_b post-mortem -> 200 OK
    res_get_pm_b = client.get(f"/api/v1/incidents/{inc_b.id}/post-mortem", headers=headers_multi)
    assert res_get_pm_b.status_code == 200
    assert res_get_pm_b.json()["incident_id"] == inc_b.id
    assert res_get_pm_b.json()["organization_id"] == str(org_b.id)

    # Foreign-tenant user retrieves inc_b post-mortem -> 404 Not Found
    res_foreign_get_pm = client.get(f"/api/v1/incidents/{inc_b.id}/post-mortem", headers=headers_single)
    assert res_foreign_get_pm.status_code == 404
    assert f"Post-mortem report not found for incident '{inc_b.id}'." in res_foreign_get_pm.json()["detail"]

    # 5. Post-mortem listing: GET /post-mortems
    # Single-org user with omitted organization_id -> 200 OK
    res_list_single = client.get("/api/v1/post-mortems", headers=headers_single)
    assert res_list_single.status_code == 200

    # Multi-org user with omitted organization_id -> 403 Forbidden (ambiguous)
    res_list_multi_ambig = client.get("/api/v1/post-mortems", headers=headers_multi)
    assert res_list_multi_ambig.status_code == 403
    assert "organization_id is required when user belongs to multiple organizations." in res_list_multi_ambig.json()["detail"]

    # Multi-org user with explicit authorized organization_id -> 200 OK
    res_list_multi_explicit = client.get(f"/api/v1/post-mortems?organization_id={org_b.id}", headers=headers_multi)
    assert res_list_multi_explicit.status_code == 200
    assert len(res_list_multi_explicit.json()) == 1

    # 6. Guardrail listing: GET /guardrails
    # Multi-org user with omitted organization_id -> 403 Forbidden
    res_gr_multi_ambig = client.get("/api/v1/guardrails", headers=headers_multi)
    assert res_gr_multi_ambig.status_code == 403
    assert "organization_id is required when user belongs to multiple organizations." in res_gr_multi_ambig.json()["detail"]

    # Multi-org user with explicit authorized organization_id -> 200 OK
    res_gr_multi_explicit = client.get(f"/api/v1/guardrails?organization_id={org_b.id}", headers=headers_multi)
    assert res_gr_multi_explicit.status_code == 200

    # 7. Guardrail evaluations: GET /guardrails/{guardrail_id}/evaluations
    # Fetch guardrail created during PM generation in Org B
    gr_b = db_session.query(PreventiveGuardrailRecord).filter(PreventiveGuardrailRecord.organization_id == org_b.id).first()
    if gr_b:
        # Multi-org user accesses guardrail evaluations with omitted organization_id -> 200 OK
        res_gr_evals = client.get(f"/api/v1/guardrails/{gr_b.id}/evaluations", headers=headers_multi)
        assert res_gr_evals.status_code == 200

        # Foreign-tenant user accesses Org B guardrail evaluations -> 404 Not Found
        res_foreign_gr_evals = client.get(f"/api/v1/guardrails/{gr_b.id}/evaluations", headers=headers_single)
        assert res_foreign_gr_evals.status_code == 404
        assert f"Preventive guardrail '{gr_b.id}' not found." in res_foreign_gr_evals.json()["detail"]


def test_rg_sec_002e_webhook_telemetry_explicit_organization_selection(client: TestClient, db_session: Session):
    """Test 54: Webhook telemetry ingestion enforces explicit organization selection and tenant attribution."""
    org_1 = create_test_org(db_session, "Webhook Org 1")
    org_2 = create_test_org(db_session, "Webhook Org 2")
    org_foreign = create_test_org(db_session, "Webhook Foreign Org")

    # Single-org user (Org 1)
    token_single, user_single = create_test_user(client, db_session, "webhook_single_user")
    make_single_org_user(db_session, user_single, org_1, "operator", ["org:read", "org:write"])
    headers_single = {"Authorization": f"Bearer {token_single}"}

    # 1. Single-org user: omitted organization_id -> 202 Accepted (unambiguous)
    payload_1 = {
        "service": "checkout-svc",
        "event_type": "METRIC",
        "metric_name": "http_request_p99_latency_ms",
        "metric_value": 150.0,
        "latency_ms": 150.0,
        "status_code": 200,
    }
    res_single = client.post("/api/v1/telemetry/webhook", headers=headers_single, json=payload_1)
    assert res_single.status_code == 202
    assert res_single.json()["status"] == "ACCEPTED"

    # Verify database state: Service, Project, Environment attributed to Org 1
    proj_1 = db_session.query(Project).filter(Project.organization_id == org_1.id).first()
    assert proj_1 is not None
    svc_1 = db_session.query(Service).filter(Service.name == "checkout-svc").first()
    assert svc_1 is not None
    env_1 = db_session.query(Environment).filter(Environment.id == svc_1.environment_id).first()
    assert env_1.project_id == proj_1.id

    # Multi-org user (Org 1 and Org 2)
    token_multi, user_multi = create_test_user(client, db_session, "webhook_multi_user")
    make_multi_org_user(
        db_session,
        user_multi,
        [
            (org_1, "operator_1", ["org:read", "org:write"]),
            (org_2, "operator_2", ["org:read", "org:write"]),
        ],
    )
    headers_multi = {"Authorization": f"Bearer {token_multi}"}

    # 2. Multi-org user: omitted organization_id -> 403 Forbidden (ambiguous, no memberships[0] guessing)
    payload_ambig = {
        "service": "payment-multi-svc",
        "event_type": "LOG",
        "level": "INFO",
        "message": "Payment processing test",
    }
    res_ambig = client.post("/api/v1/telemetry/webhook", headers=headers_multi, json=payload_ambig)
    assert res_ambig.status_code == 403
    assert "organization_id is required when user belongs to multiple organizations." in res_ambig.json()["detail"]

    # Verify no service or project was auto-provisioned in either org for the ambiguous call
    assert db_session.query(Service).filter(Service.name == "payment-multi-svc").count() == 0

    # 3. Multi-org user: explicit authorized organization_id via query param -> 202 Accepted
    res_explicit_query = client.post(
        f"/api/v1/telemetry/webhook?organization_id={org_2.id}",
        headers=headers_multi,
        json=payload_ambig,
    )
    assert res_explicit_query.status_code == 202
    assert res_explicit_query.json()["status"] == "ACCEPTED"

    # Verify service is attributed to Org 2, NOT Org 1
    svc_multi = db_session.query(Service).filter(Service.name == "payment-multi-svc").first()
    assert svc_multi is not None
    env_multi = db_session.query(Environment).filter(Environment.id == svc_multi.environment_id).first()
    proj_multi = db_session.query(Project).filter(Project.id == env_multi.project_id).first()
    assert proj_multi.organization_id == org_2.id

    # 4. Multi-org user: explicit authorized organization_id via payload JSON field -> 202 Accepted
    payload_with_org = {
        "organization_id": str(org_2.id),
        "service": "order-mgmt-svc",
        "event_type": "METRIC",
        "metric_name": "db_query_time_ms",
        "metric_value": 45.0,
    }
    res_explicit_body = client.post("/api/v1/telemetry/webhook", headers=headers_multi, json=payload_with_org)
    assert res_explicit_body.status_code == 202
    assert res_explicit_body.json()["status"] == "ACCEPTED"

    # 5. Conflicting organization_id: Query Org 1 + Payload Org 2 -> HTTP 400 Bad Request
    payload_conflict = {
        "organization_id": str(org_2.id),
        "service": "conflict-webhook-svc",
        "event_type": "LOG",
        "message": "Conflicting webhook payload",
    }
    count_projects_before = db_session.query(Project).count()
    count_envs_before = db_session.query(Environment).count()
    count_svcs_before = db_session.query(Service).count()
    count_flows_before = db_session.query(BusinessFlow).count()
    count_sources_before = db_session.query(TelemetrySource).count()
    count_events_before = db_session.query(TelemetryEvent).count()

    res_conflict = client.post(
        f"/api/v1/telemetry/webhook?organization_id={org_1.id}",
        headers=headers_multi,
        json=payload_conflict,
    )
    assert res_conflict.status_code == 400
    assert "Conflicting organization_id provided in query parameter and payload body." in res_conflict.json()["detail"]

    # Verify zero side effects on 400 rejection
    assert db_session.query(Service).filter(Service.name == "conflict-webhook-svc").count() == 0
    assert db_session.query(Project).count() == count_projects_before
    assert db_session.query(Environment).count() == count_envs_before
    assert db_session.query(Service).count() == count_svcs_before
    assert db_session.query(BusinessFlow).count() == count_flows_before
    assert db_session.query(TelemetrySource).count() == count_sources_before
    assert db_session.query(TelemetryEvent).count() == count_events_before

    # 6. Matching query and payload organization IDs -> 202 Accepted
    payload_matching = {
        "organization_id": str(org_2.id),
        "service": "matching-webhook-svc",
        "event_type": "LOG",
        "message": "Matching webhook payload",
    }
    res_matching = client.post(
        f"/api/v1/telemetry/webhook?organization_id={org_2.id}",
        headers=headers_multi,
        json=payload_matching,
    )
    assert res_matching.status_code == 202
    assert res_matching.json()["status"] == "ACCEPTED"
    assert db_session.query(Service).filter(Service.name == "matching-webhook-svc").first() is not None

    # 7. Explicit unauthorized organization_id via payload -> 403 Forbidden
    payload_unauth = {
        "organization_id": str(org_foreign.id),
        "service": "unauthorized-svc",
        "event_type": "LOG",
    }
    res_unauth = client.post("/api/v1/telemetry/webhook", headers=headers_multi, json=payload_unauth)
    assert res_unauth.status_code == 403
    assert f"Not authorized for requested organization '{org_foreign.id}'." in res_unauth.json()["detail"]
    assert db_session.query(Service).filter(Service.name == "unauthorized-svc").count() == 0

    # 8. Explicit unauthorized organization_id via query param -> 403 Forbidden
    res_unauth_query = client.post(
        f"/api/v1/telemetry/webhook?organization_id={org_foreign.id}",
        headers=headers_multi,
        json=payload_ambig,
    )
    assert res_unauth_query.status_code == 403
    assert f"Not authorized for requested organization '{org_foreign.id}'." in res_unauth_query.json()["detail"]

    # 9. User with no memberships -> 403 Forbidden
    token_noperm, user_noperm = create_test_user(client, db_session, "webhook_noperm_user")
    db_session.query(OrganizationMember).filter(OrganizationMember.user_id == user_noperm.id).delete()
    db_session.commit()
    db_session.refresh(user_noperm)
    headers_noperm = {"Authorization": f"Bearer {token_noperm}"}
    res_noperm = client.post("/api/v1/telemetry/webhook", headers=headers_noperm, json=payload_1)
    assert res_noperm.status_code == 403
    assert "User has no workspace organization membership." in res_noperm.json()["detail"]


def test_rg_sec_002e_reliability_policy_explicit_organization_selection(client: TestClient, db_session: Session):
    """Test 55: Reliability policy listing and decision enforce explicit organization selection and tenant boundaries."""
    org_1 = create_test_org(db_session, "Policy Explicit Org 1")
    org_2 = create_test_org(db_session, "Policy Explicit Org 2")
    org_foreign = create_test_org(db_session, "Policy Foreign Org")

    policy_1 = ReliabilityPolicyRecord(
        id=f"RLP-1-{uuid.uuid4().hex[:6]}",
        organization_id=org_1.id,
        slo_id=f"SLO-{uuid.uuid4().hex[:6]}",
        policy_name="Org 1 Reliability Policy",
        trigger_budget_status="BREACHING",
        action_type="RECOMMEND_GUARDRAIL_REVIEW",
        status="PROPOSED",
    )
    policy_2 = ReliabilityPolicyRecord(
        id=f"RLP-2-{uuid.uuid4().hex[:6]}",
        organization_id=org_2.id,
        slo_id=f"SLO-{uuid.uuid4().hex[:6]}",
        policy_name="Org 2 Reliability Policy",
        trigger_budget_status="BREACHING",
        action_type="FREEZE_DEPLOYMENTS",
        status="PROPOSED",
    )
    db_session.add_all([policy_1, policy_2])
    db_session.commit()

    # Single-org user (Org 1)
    token_single, user_single = create_test_user(client, db_session, "pol_single_user")
    make_single_org_user(db_session, user_single, org_1, "member", ["policy:read", "policy:write"])
    headers_single = {"Authorization": f"Bearer {token_single}"}

    # 1. Single-org user with omitted organization_id -> 200 OK
    res_single = client.get("/api/v1/reliability-policies", headers=headers_single)
    assert res_single.status_code == 200
    assert len(res_single.json()) == 1
    assert res_single.json()[0]["id"] == policy_1.id

    # Multi-org user (Org 1 and Org 2)
    token_multi, user_multi = create_test_user(client, db_session, "pol_multi_user")
    make_multi_org_user(
        db_session,
        user_multi,
        [
            (org_1, "member_1", ["policy:read", "policy:write"]),
            (org_2, "member_2", ["policy:read", "policy:write"]),
        ],
    )
    headers_multi = {"Authorization": f"Bearer {token_multi}"}

    # 2. Multi-org user with omitted organization_id -> 403 Forbidden (ambiguous)
    res_multi_ambig = client.get("/api/v1/reliability-policies", headers=headers_multi)
    assert res_multi_ambig.status_code == 403
    assert "organization_id is required when user belongs to multiple organizations." in res_multi_ambig.json()["detail"]

    # 3. Multi-org user with explicit authorized organization_id -> 200 OK
    res_multi_org_2 = client.get(f"/api/v1/reliability-policies?organization_id={org_2.id}", headers=headers_multi)
    assert res_multi_org_2.status_code == 200
    assert len(res_multi_org_2.json()) == 1
    assert res_multi_org_2.json()[0]["id"] == policy_2.id

    # 4. Explicit unauthorized organization_id -> 403 Forbidden
    res_unauth = client.get(f"/api/v1/reliability-policies?organization_id={org_foreign.id}", headers=headers_multi)
    assert res_unauth.status_code == 403
    assert f"Not authorized for requested organization '{org_foreign.id}'." in res_unauth.json()["detail"]

    # 5. Foreign policy decision attempt -> 404 Not Found
    res_foreign_dec = client.post(
        f"/api/v1/reliability-policies/{policy_2.id}/decision",
        headers=headers_single,
        json={"decision": "APPROVE"},
    )
    assert res_foreign_dec.status_code == 404
    assert f"Reliability policy '{policy_2.id}' not found." in res_foreign_dec.json()["detail"]
    db_session.refresh(policy_2)
    assert policy_2.status == "PROPOSED"







