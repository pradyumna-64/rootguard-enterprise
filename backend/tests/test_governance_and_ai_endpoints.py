"""Backend integration tests for Governance & AI Reasoning endpoints (Sprint F5.8)."""

import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def get_auth_token(client: TestClient) -> str:
    """Helper to register/login a test user and obtain JWT token."""
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@enterprise.io", "password": "SecurePassword123!"},
    )
    if login_resp.status_code == 200:
        return login_resp.json()["access_token"]

    client.post(
        "/api/v1/auth/register",
        json={
            "email": "admin@enterprise.io",
            "password": "SecurePassword123!",
            "full_name": "Admin User",
        },
    )

    login_resp_2 = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@enterprise.io", "password": "SecurePassword123!"},
    )
    return login_resp_2.json()["access_token"]


@pytest.fixture
def mock_ai_event_publisher(monkeypatch):
    """Intercept external event publisher dispatch in AI endpoint tests to prevent Redis connection stalls."""
    from unittest.mock import AsyncMock

    mock_pub = AsyncMock(return_value="evt-mock-stream-id")
    monkeypatch.setattr(
        "app.services.event_publisher.EventPublisher.publish_event",
        mock_pub,
    )
    return mock_pub


def test_ai_reasoning_analyze_endpoint(client: TestClient, db_session: Session, mock_ai_event_publisher):
    token = get_auth_token(client)
    from app.models.identity import User
    from app.models.incident import IncidentRecord
    user = db_session.query(User).filter(User.email == "admin@enterprise.io").first()
    org_id = user.memberships[0].organization_id

    # Seed the required persisted IncidentRecord for the test organization if not present
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.id == "INC-9041").first()
    if not inc:
        inc = IncidentRecord(
            id="INC-9041",
            organization_id=org_id,
            title="Payment Gateway Database Connection Exhaustion",
            service_name="payment-gateway",
            severity="HIGH",
            status="OPEN",
        )
        db_session.add(inc)
        db_session.commit()
    elif inc.organization_id != org_id:
        inc.organization_id = org_id
        db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}

    response = client.post(
        "/api/v1/ai/reasoning/analyze",
        json={"incident_id": "INC-9041", "service_name": "payment-gateway"},
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["incident_id"] == "INC-9041"
    assert data["provider_type"] in ["MOCK_FALLBACK", "OPENAI", "ANTHROPIC", "GEMINI"]
    assert "primary_root_cause" in data
    assert "explainable_summary" in data
    # RG-TEN-001: Verify event was published with authoritative tenant org_id and not org-enterprise-default
    assert mock_ai_event_publisher.called
    published_evt = mock_ai_event_publisher.call_args[0][0]
    assert published_evt.organizationId == str(org_id)
    assert published_evt.organizationId != "org-enterprise-default"


def test_ai_remediation_plan_endpoint(
    client: TestClient, db_session: Session, mock_ai_event_publisher
):
    token = get_auth_token(client)
    from app.models.identity import User
    from app.models.incident import IncidentRecord
    user = db_session.query(User).filter(User.email == "admin@enterprise.io").first()
    org_id = user.memberships[0].organization_id

    # Seed the required persisted IncidentRecord for the test organization
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.id == "INC-9041").first()
    if not inc:
        inc = IncidentRecord(
            id="INC-9041",
            organization_id=org_id,
            title="Payment Gateway Database Connection Exhaustion",
            service_name="payment-gateway",
            severity="HIGH",
            status="OPEN",
        )
        db_session.add(inc)
        db_session.commit()
    elif inc.organization_id != org_id:
        inc.organization_id = org_id
        db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}

    response = client.post(
        "/api/v1/ai/remediation/plan",
        json={"incident_id": "INC-9041", "rca_session_id": "rca-session-9041"},
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["incident_id"] == "INC-9041"
    assert "matched_playbook" in data
    assert len(data["immediate_actions"]) > 0
    # RG-TEN-001: Verify event was published with authoritative tenant org_id and not org-enterprise-default
    assert mock_ai_event_publisher.called
    published_evt = mock_ai_event_publisher.call_args[0][0]
    assert published_evt.organizationId == str(org_id)
    assert published_evt.organizationId != "org-enterprise-default"


@pytest.fixture
def mock_remediation_worker(monkeypatch):
    """Intercept remediation worker dispatch from governance approval to prevent unmanaged background tasks."""
    from unittest.mock import AsyncMock

    mock = AsyncMock(return_value=True)
    monkeypatch.setattr(
        "app.api.v1.governance.process_remediation_execution_closed_loop",
        mock,
    )
    monkeypatch.setattr(
        "app.workers.remediation_worker.process_remediation_execution_closed_loop",
        mock,
    )
    return mock


def test_governance_requests_and_decision_lifecycle(
    client: TestClient, db_session: Session, mock_remediation_worker
):
    token = get_auth_token(client)
    from app.models.identity import User
    from app.models.governance import GovernanceApprovalRequest
    user = db_session.query(User).filter(User.email == "admin@enterprise.io").first()
    org_id = user.memberships[0].organization_id

    req = GovernanceApprovalRequest(
        id=f"REQ-GOV-TEST-{uuid.uuid4().hex[:6]}",
        organization_id=org_id,
        incident_id="INC-9041",
        remediation_plan_id="REM-9041",
        action_title="Recycle DB Pool",
        status="PENDING",
    )
    db_session.add(req)
    db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}

    # 1. GET requests
    resp = client.get("/api/v1/governance/requests", headers=headers)
    assert resp.status_code == 200
    requests = resp.json()
    assert len(requests) > 0
    target_id = req.id

    # 2. POST decision APPROVE
    approve_resp = client.post(
        f"/api/v1/governance/requests/{target_id}/decision",
        json={
            "decision": "APPROVE",
            "reviewer": "Alex Chen (Lead SRE)",
            "justification": "Automated test approval.",
        },
        headers=headers,
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "APPROVED"

    # 3. GET audit logs
    audit_resp = client.get("/api/v1/governance/audit-logs", headers=headers)
    assert audit_resp.status_code == 200
    logs = audit_resp.json()
    assert len(logs) > 0


def test_governance_decision_validation_failure(client: TestClient, db_session: Session):
    token = get_auth_token(client)
    from app.models.identity import User
    from app.models.governance import GovernanceApprovalRequest
    user = db_session.query(User).filter(User.email == "admin@enterprise.io").first()
    org_id = user.memberships[0].organization_id

    req = GovernanceApprovalRequest(
        id=f"REQ-INVALID-TEST-{uuid.uuid4().hex[:6]}",
        organization_id=org_id,
        incident_id="INC-9041",
        remediation_plan_id="REM-9041",
        action_title="Recycle DB Pool",
        status="PENDING",
    )
    db_session.add(req)
    db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}

    response = client.post(
        f"/api/v1/governance/requests/{req.id}/decision",
        json={"decision": "INVALID_DECISION", "reviewer": "Tester"},
        headers=headers,
    )
    assert response.status_code == 400


def test_governance_decision_service_name_serialization(
    client: TestClient, db_session: Session, mock_remediation_worker
):
    """Regression test: verify service_name serialization in decide_approval_request for populated and nullable cases."""
    token = get_auth_token(client)
    from app.models.identity import User
    from app.models.governance import GovernanceApprovalRequest

    user = db_session.query(User).filter(User.email == "admin@enterprise.io").first()
    org_id = user.memberships[0].organization_id
    headers = {"Authorization": f"Bearer {token}"}

    # Case 1: Populated service_name
    req_populated = GovernanceApprovalRequest(
        id=f"REQ-POP-{uuid.uuid4().hex[:6]}",
        organization_id=org_id,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-9041",
        action_title="Recycle DB Pool",
        status="PENDING",
    )
    db_session.add(req_populated)
    db_session.commit()

    resp_pop = client.post(
        f"/api/v1/governance/requests/{req_populated.id}/decision",
        json={
            "decision": "APPROVE",
            "reviewer": "Lead SRE",
            "justification": "Approved payment gateway pool recycle.",
        },
        headers=headers,
    )
    assert resp_pop.status_code == 200
    data_pop = resp_pop.json()
    assert data_pop["status"] == "APPROVED"
    assert data_pop["service_name"] == "payment-gateway"

    # Verify idempotent re-decision preserves populated service_name
    resp_pop_idempotent = client.post(
        f"/api/v1/governance/requests/{req_populated.id}/decision",
        json={"decision": "APPROVE"},
        headers=headers,
    )
    assert resp_pop_idempotent.status_code == 200
    assert resp_pop_idempotent.json()["service_name"] == "payment-gateway"

    # Case 2: Nullable / None service_name
    req_null = GovernanceApprovalRequest(
        id=f"REQ-NULL-{uuid.uuid4().hex[:6]}",
        organization_id=org_id,
        incident_id="INC-9042",
        service_name=None,
        remediation_plan_id="REM-9042",
        action_title="Restart Generic Node",
        status="PENDING",
    )
    db_session.add(req_null)
    db_session.commit()

    resp_null = client.post(
        f"/api/v1/governance/requests/{req_null.id}/decision",
        json={
            "decision": "REJECT",
            "reviewer": "Lead SRE",
            "justification": "Rejected unassigned service action.",
        },
        headers=headers,
    )
    assert resp_null.status_code == 200
    data_null = resp_null.json()
    assert data_null["status"] == "REJECTED"
    assert data_null["service_name"] is None

    # Verify idempotent re-decision preserves None service_name
    resp_null_idempotent = client.post(
        f"/api/v1/governance/requests/{req_null.id}/decision",
        json={"decision": "REJECT"},
        headers=headers,
    )
    assert resp_null_idempotent.status_code == 200
    assert resp_null_idempotent.json()["service_name"] is None


def create_user_with_role(
    client: TestClient,
    db_session: Session,
    org_id: uuid.UUID,
    role_code: str,
    email: str | None = None,
) -> tuple[str, "User"]:
    """Helper to create a user and assign them to an organization with a specific role code."""
    from app.models.identity import OrganizationMember, Role, User

    email = email or f"user_{role_code}_{uuid.uuid4().hex[:6]}@enterprise.io"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": f"User {role_code}",
        },
    )
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    token = login_resp.json()["access_token"]
    user = db_session.query(User).filter(User.email == email).first()

    role = (
        db_session.query(Role)
        .filter(Role.organization_id == org_id, Role.code == role_code)
        .first()
    )
    if not role:
        role = Role(
            name=role_code.replace("_", " ").title(),
            code=role_code,
            organization_id=org_id,
        )
        db_session.add(role)
        db_session.commit()
        db_session.refresh(role)

    mem = (
        db_session.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == user.id,
        )
        .first()
    )
    if not mem:
        mem = OrganizationMember(
            user_id=user.id,
            organization_id=org_id,
            role_id=role.id,
        )
        db_session.add(mem)
        db_session.commit()
    else:
        mem.role_id = role.id
        db_session.commit()

    db_session.refresh(user)
    return token, user


def test_governance_decision_role_based_authorization_enforcement(
    client: TestClient, db_session: Session, mock_remediation_worker
):
    """RG-SEC-001: Enforce role-based authorization: insufficient role 403, rejection denied, state unchanged."""
    from app.models.governance import GovernanceApprovalRequest
    from app.models.identity import Organization
    from app.models.remediation import RemediationExecutionRecord

    # Create a fresh isolated organization
    org = Organization(name="Auth Test Org", slug=f"auth-test-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()
    db_session.refresh(org)

    req = GovernanceApprovalRequest(
        id=f"REQ-AUTH-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-9041",
        action_title="Recycle DB Connection Pool",
        sign_off_level="SRE_MANAGER",
        status="PENDING",
    )
    db_session.add(req)
    db_session.commit()

    # 1. User with insufficient role ('org_member') receives HTTP 403 on APPROVE attempt
    token_member, _ = create_user_with_role(client, db_session, org.id, "org_member")
    headers_member = {"Authorization": f"Bearer {token_member}"}

    res_member_approve = client.post(
        f"/api/v1/governance/requests/{req.id}/decision",
        json={"decision": "APPROVE", "reviewer": "Ordinary Member"},
        headers=headers_member,
    )
    assert res_member_approve.status_code == 403
    assert "insufficient authority" in res_member_approve.json()["detail"].lower()

    # 2. Unauthorized user receives HTTP 403 on REJECT attempt as well
    res_member_reject = client.post(
        f"/api/v1/governance/requests/{req.id}/decision",
        json={"decision": "REJECT", "reviewer": "Ordinary Member"},
        headers=headers_member,
    )
    assert res_member_reject.status_code == 403
    assert "insufficient authority" in res_member_reject.json()["detail"].lower()

    # 3. Governance request status remains completely unchanged (PENDING)
    db_session.refresh(req)
    assert req.status == "PENDING"
    assert req.reviewer is None

    # 4. Zero RemediationExecutionRecord created by unauthorized attempt
    exec_count = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.governance_request_id == req.id)
        .count()
    )
    assert exec_count == 0

    # 5. User with authorized role ('sre_manager') can successfully APPROVE
    token_manager, _ = create_user_with_role(client, db_session, org.id, "sre_manager")
    headers_manager = {"Authorization": f"Bearer {token_manager}"}

    res_manager = client.post(
        f"/api/v1/governance/requests/{req.id}/decision",
        json={"decision": "APPROVE", "reviewer": "SRE Manager", "justification": "Authorized sign-off."},
        headers=headers_manager,
    )
    assert res_manager.status_code == 200
    assert res_manager.json()["status"] == "APPROVED"
    assert res_manager.json()["service_name"] == "payment-gateway"

    db_session.refresh(req)
    assert req.status == "APPROVED"

    # 6. Verify that approval created expected RemediationExecutionRecord
    exec_rec = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.governance_request_id == req.id)
        .first()
    )
    assert exec_rec is not None
    assert exec_rec.status == "PENDING"
    assert exec_rec.remediation_plan_id == "REM-9041"
    assert exec_rec.incident_id == "INC-9041"

    # 7. Verify that the worker dispatch is intercepted
    assert mock_remediation_worker.called
    assert mock_remediation_worker.call_count >= 1


def test_governance_decision_cross_tenant_and_multi_org_isolation(
    client: TestClient, db_session: Session, mock_remediation_worker
):
    """RG-SEC-001: Cross-tenant cannot authorize; multiple memberships resolve strictly by request organization."""
    from app.models.governance import GovernanceApprovalRequest
    from app.models.identity import Organization

    org_a = Organization(name="Tenant A", slug=f"tenant-a-{uuid.uuid4().hex[:6]}")
    org_b = Organization(name="Tenant B", slug=f"tenant-b-{uuid.uuid4().hex[:6]}")
    db_session.add_all([org_a, org_b])
    db_session.commit()

    req_a = GovernanceApprovalRequest(
        id=f"REQ-TENANT-A-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-A",
        action_title="Action A",
        sign_off_level="SRE_MANAGER",
        status="PENDING",
    )
    req_b = GovernanceApprovalRequest(
        id=f"REQ-TENANT-B-{uuid.uuid4().hex[:6]}",
        organization_id=org_b.id,
        incident_id="INC-9042",
        service_name="checkout-service",
        remediation_plan_id="REM-B",
        action_title="Action B",
        sign_off_level="SRE_MANAGER",
        status="PENDING",
    )
    db_session.add_all([req_a, req_b])
    db_session.commit()

    # User B is owner in Org B, but NOT a member in Org A
    token_b, _ = create_user_with_role(client, db_session, org_b.id, "owner")
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Cross-tenant access to Req A returns 404 (not visible to Tenant B)
    cross_res = client.post(
        f"/api/v1/governance/requests/{req_a.id}/decision",
        json={"decision": "APPROVE"},
        headers=headers_b,
    )
    assert cross_res.status_code == 404

    # Multi-org user: Owner in Org B, but only ordinary 'org_member' in Org A
    token_multi, user_multi = create_user_with_role(
        client, db_session, org_b.id, "owner", email=f"multi_{uuid.uuid4().hex[:6]}@enterprise.io"
    )
    # Add User Multi as org_member in Org A
    create_user_with_role(client, db_session, org_a.id, "org_member", email=user_multi.email)
    headers_multi = {"Authorization": f"Bearer {token_multi}"}

    # Multi-org user attempts decision on Req A in Org A -> rejected 403 (membership in Org A is only org_member)
    res_multi_a = client.post(
        f"/api/v1/governance/requests/{req_a.id}/decision",
        json={"decision": "APPROVE"},
        headers=headers_multi,
    )
    assert res_multi_a.status_code == 403
    assert "insufficient authority" in res_multi_a.json()["detail"].lower()

    # Same Multi-org user attempts decision on Req B in Org B -> succeeds 200 (owner in Org B)
    res_multi_b = client.post(
        f"/api/v1/governance/requests/{req_b.id}/decision",
        json={"decision": "APPROVE", "reviewer": "Multi Owner B"},
        headers=headers_multi,
    )
    assert res_multi_b.status_code == 200
    assert res_multi_b.json()["status"] == "APPROVED"


def test_governance_decision_hierarchical_sign_off_levels(
    client: TestClient, db_session: Session, mock_remediation_worker
):
    """RG-SEC-001: Enforce sign-off level granularity: SRE Manager cannot approve EXECUTIVE; Executive can."""
    from app.models.governance import GovernanceApprovalRequest
    from app.models.identity import Organization

    org = Organization(name="Hierarchy Org", slug=f"hier-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    req_exec = GovernanceApprovalRequest(
        id=f"REQ-EXEC-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-EXEC",
        action_title="Critical Production Rollback",
        sign_off_level="EXECUTIVE",
        status="PENDING",
    )
    db_session.add(req_exec)
    db_session.commit()

    token_sre_mgr, _ = create_user_with_role(client, db_session, org.id, "sre_manager")
    headers_sre_mgr = {"Authorization": f"Bearer {token_sre_mgr}"}

    # SRE Manager cannot approve EXECUTIVE sign-off level -> 403
    res_sre_mgr = client.post(
        f"/api/v1/governance/requests/{req_exec.id}/decision",
        json={"decision": "APPROVE", "reviewer": "SRE Manager"},
        headers=headers_sre_mgr,
    )
    assert res_sre_mgr.status_code == 403
    assert "insufficient authority" in res_sre_mgr.json()["detail"].lower()

    # Executive can approve EXECUTIVE sign-off level -> 200
    token_exec, _ = create_user_with_role(client, db_session, org.id, "executive")
    headers_exec = {"Authorization": f"Bearer {token_exec}"}

    res_exec = client.post(
        f"/api/v1/governance/requests/{req_exec.id}/decision",
        json={"decision": "APPROVE", "reviewer": "VP / Executive"},
        headers=headers_exec,
    )
    assert res_exec.status_code == 200
    assert res_exec.json()["status"] == "APPROVED"

    # Idempotent re-decision from unauthorized user on finalized request is also rejected (403)
    res_sre_mgr_idemp = client.post(
        f"/api/v1/governance/requests/{req_exec.id}/decision",
        json={"decision": "APPROVE"},
        headers=headers_sre_mgr,
    )
    assert res_sre_mgr_idemp.status_code == 403


def test_governance_decision_dual_person_blocked_for_all_roles_including_admin_and_superuser(
    client: TestClient, db_session: Session, mock_remediation_worker
):
    """RG-SEC-001 / RG-GOV-001: DUAL_PERSON sign-off is blocked for all users including admins and superusers."""
    from app.models.governance import GovernanceApprovalRequest
    from app.models.identity import Organization, User
    from app.models.remediation import RemediationExecutionRecord

    org = Organization(name="Dual Person Org", slug=f"dual-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    req = GovernanceApprovalRequest(
        id=f"REQ-DUAL-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-DUAL",
        action_title="Multi-region DNS Cutover",
        sign_off_level="DUAL_PERSON",
        status="PENDING",
    )
    db_session.add(req)
    db_session.commit()

    # Roles to test
    roles_to_test = ["sre_manager", "director", "executive", "admin", "org_admin", "owner"]
    for r_code in roles_to_test:
        token, _ = create_user_with_role(client, db_session, org.id, r_code)
        headers = {"Authorization": f"Bearer {token}"}
        resp = client.post(
            f"/api/v1/governance/requests/{req.id}/decision",
            json={"decision": "APPROVE", "reviewer": f"Reviewer {r_code}"},
            headers=headers,
        )
        assert resp.status_code == 403, f"Role {r_code} should be blocked for DUAL_PERSON"
        assert "dual_person" in resp.json()["detail"].lower()

    # Superuser is ALSO blocked
    token_su, user_su = create_user_with_role(client, db_session, org.id, "owner")
    user_su.is_superuser = True
    db_session.commit()
    headers_su = {"Authorization": f"Bearer {token_su}"}

    resp_su = client.post(
        f"/api/v1/governance/requests/{req.id}/decision",
        json={"decision": "APPROVE", "reviewer": "Platform Superuser"},
        headers=headers_su,
    )
    assert resp_su.status_code == 403
    assert "dual_person" in resp_su.json()["detail"].lower()

    # Reject attempt is also blocked
    resp_reject = client.post(
        f"/api/v1/governance/requests/{req.id}/decision",
        json={"decision": "REJECT"},
        headers=headers_su,
    )
    assert resp_reject.status_code == 403

    # State remains PENDING, no execution record created
    db_session.refresh(req)
    assert req.status == "PENDING"
    assert req.reviewer is None
    exec_count = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.governance_request_id == req.id)
        .count()
    )
    assert exec_count == 0


def test_governance_decision_secops_lead_independent_authorization(
    client: TestClient, db_session: Session, mock_remediation_worker
):
    """RG-SEC-001: SECOPS_LEAD requires explicit SecOps role in the exact organization (no admin/superuser bypass)."""
    from app.models.governance import GovernanceApprovalRequest
    from app.models.identity import Organization

    org_a = Organization(name="SecOps Org A", slug=f"secops-a-{uuid.uuid4().hex[:6]}")
    org_b = Organization(name="SecOps Org B", slug=f"secops-b-{uuid.uuid4().hex[:6]}")
    db_session.add_all([org_a, org_b])
    db_session.commit()

    req_a = GovernanceApprovalRequest(
        id=f"REQ-SECOPS-A-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-SEC-A",
        action_title="Isolate Compromised Ingress",
        sign_off_level="SECOPS_LEAD",
        status="PENDING",
    )
    db_session.add(req_a)
    db_session.commit()

    # 1. Non-SecOps roles in Org A (owner, org_admin, admin, director, executive, sre_manager) are blocked
    unauthorized_roles = ["owner", "org_admin", "admin", "director", "executive", "vp", "sre_manager", "org_member"]
    for r_code in unauthorized_roles:
        t, _ = create_user_with_role(client, db_session, org_a.id, r_code)
        res = client.post(
            f"/api/v1/governance/requests/{req_a.id}/decision",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {t}"},
        )
        assert res.status_code == 403, f"Role {r_code} should be denied for SECOPS_LEAD"
        assert "insufficient authority" in res.json()["detail"].lower()

    # 2. Superuser without SecOps role in Org A is denied
    t_su, u_su = create_user_with_role(client, db_session, org_a.id, "owner")
    u_su.is_superuser = True
    db_session.commit()
    res_su = client.post(
        f"/api/v1/governance/requests/{req_a.id}/decision",
        json={"decision": "APPROVE"},
        headers={"Authorization": f"Bearer {t_su}"},
    )
    assert res_su.status_code == 403
    assert "insufficient authority" in res_su.json()["detail"].lower()

    # 3. SecOps lead in Org B cannot authorize Org A
    t_sec_b, _ = create_user_with_role(client, db_session, org_b.id, "secops_lead")
    res_sec_b = client.post(
        f"/api/v1/governance/requests/{req_a.id}/decision",
        json={"decision": "APPROVE"},
        headers={"Authorization": f"Bearer {t_sec_b}"},
    )
    assert res_sec_b.status_code == 404

    # 4. User with 'security_lead' in Org A succeeds
    t_seclead, _ = create_user_with_role(client, db_session, org_a.id, "security_lead")
    req_a2 = GovernanceApprovalRequest(
        id=f"REQ-SECOPS-A2-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        incident_id="INC-9042",
        service_name="payment-gateway",
        remediation_plan_id="REM-SEC-A2",
        action_title="Revoke Compromised Certificates",
        sign_off_level="SECOPS_LEAD",
        status="PENDING",
    )
    db_session.add(req_a2)
    db_session.commit()

    res_seclead = client.post(
        f"/api/v1/governance/requests/{req_a2.id}/decision",
        json={"decision": "APPROVE", "reviewer": "Security Lead A"},
        headers={"Authorization": f"Bearer {t_seclead}"},
    )
    assert res_seclead.status_code == 200
    assert res_seclead.json()["status"] == "APPROVED"

    # 5. User with 'secops_lead' in Org A succeeds
    t_secops, _ = create_user_with_role(client, db_session, org_a.id, "secops_lead")
    res_secops = client.post(
        f"/api/v1/governance/requests/{req_a.id}/decision",
        json={"decision": "APPROVE", "reviewer": "SecOps Lead A"},
        headers={"Authorization": f"Bearer {t_secops}"},
    )
    assert res_secops.status_code == 200
    assert res_secops.json()["status"] == "APPROVED"


def test_governance_none_and_automated_policy_decision_restrictions(
    client: TestClient, db_session: Session, mock_remediation_worker
):
    """RG-SEC-001 / Stage 2.2E-D: Exclusive policy-engine decision enforcement for NONE and AUTOMATED."""
    from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
    from app.models.identity import Organization, User
    from app.models.remediation import RemediationExecutionRecord

    org = Organization(name="Auto Policy Org", slug=f"auto-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    # Pre-create users with diverse roles in the organization
    token_member, user_member = create_user_with_role(client, db_session, org.id, "org_member")
    token_sre_mgr, user_sre_mgr = create_user_with_role(client, db_session, org.id, "sre_manager")
    token_admin, user_admin = create_user_with_role(client, db_session, org.id, "admin")
    token_eng, user_eng = create_user_with_role(client, db_session, org.id, "senior_sre")

    token_su, user_su = create_user_with_role(client, db_session, org.id, "owner")
    user_su.is_superuser = True
    db_session.commit()

    headers_member = {"Authorization": f"Bearer {token_member}"}
    headers_sre_mgr = {"Authorization": f"Bearer {token_sre_mgr}"}
    headers_admin = {"Authorization": f"Bearer {token_admin}"}
    headers_eng = {"Authorization": f"Bearer {token_eng}"}
    headers_su = {"Authorization": f"Bearer {token_su}"}

    # 1. Pending NONE + ordinary member + APPROVE -> HTTP 403
    req_none_1 = GovernanceApprovalRequest(
        id=f"REQ-NONE-MEM-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-NONE-1",
        action_title="Action None Member",
        sign_off_level="NONE",
        status="PENDING",
    )
    db_session.add(req_none_1)
    db_session.commit()

    res = client.post(
        f"/api/v1/governance/requests/{req_none_1.id}/decision",
        json={"decision": "APPROVE"},
        headers=headers_member,
    )
    assert res.status_code == 403
    assert "policy engine" in res.json()["detail"].lower()
    db_session.refresh(req_none_1)
    assert req_none_1.status == "PENDING"
    assert req_none_1.reviewer is None

    # 2. Pending NONE + ordinary member + REJECT -> HTTP 403
    res = client.post(
        f"/api/v1/governance/requests/{req_none_1.id}/decision",
        json={"decision": "REJECT"},
        headers=headers_member,
    )
    assert res.status_code == 403
    assert "policy engine" in res.json()["detail"].lower()
    db_session.refresh(req_none_1)
    assert req_none_1.status == "PENDING"

    # 3. Pending NONE + SRE Manager + APPROVE -> HTTP 403
    res = client.post(
        f"/api/v1/governance/requests/{req_none_1.id}/decision",
        json={"decision": "APPROVE", "reviewer": "SRE Manager Human"},
        headers=headers_sre_mgr,
    )
    assert res.status_code == 403
    assert "policy engine" in res.json()["detail"].lower()
    db_session.refresh(req_none_1)
    assert req_none_1.status == "PENDING"
    assert req_none_1.reviewer is None

    # 4. Pending NONE + Owner/Admin + APPROVE -> HTTP 403
    res = client.post(
        f"/api/v1/governance/requests/{req_none_1.id}/decision",
        json={"decision": "APPROVE", "reviewer": "Tenant Admin"},
        headers=headers_admin,
    )
    assert res.status_code == 403
    assert "policy engine" in res.json()["detail"].lower()
    db_session.refresh(req_none_1)
    assert req_none_1.status == "PENDING"
    assert req_none_1.reviewer is None

    # 5. Pending NONE + Superuser + APPROVE -> HTTP 403
    res = client.post(
        f"/api/v1/governance/requests/{req_none_1.id}/decision",
        json={"decision": "APPROVE", "reviewer": "Platform Superuser"},
        headers=headers_su,
    )
    assert res.status_code == 403
    assert "policy engine" in res.json()["detail"].lower()
    db_session.refresh(req_none_1)
    assert req_none_1.status == "PENDING"
    assert req_none_1.reviewer is None

    # 6. Pending AUTOMATED + authorized engineering role + APPROVE -> HTTP 403
    req_auto = GovernanceApprovalRequest(
        id=f"REQ-AUTO-ENG-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9042",
        service_name="payment-gateway",
        remediation_plan_id="REM-AUTO-1",
        action_title="Action Auto Eng",
        sign_off_level="AUTOMATED",
        status="PENDING",
    )
    db_session.add(req_auto)
    db_session.commit()

    res = client.post(
        f"/api/v1/governance/requests/{req_auto.id}/decision",
        json={"decision": "APPROVE", "reviewer": "Lead SRE"},
        headers=headers_eng,
    )
    assert res.status_code == 403
    assert "policy engine" in res.json()["detail"].lower()
    db_session.refresh(req_auto)
    assert req_auto.status == "PENDING"
    assert req_auto.reviewer is None

    # 7. Pending AUTOMATED + administrator + REJECT -> HTTP 403
    res = client.post(
        f"/api/v1/governance/requests/{req_auto.id}/decision",
        json={"decision": "REJECT", "reviewer": "Admin Reject"},
        headers=headers_admin,
    )
    assert res.status_code == 403
    assert "policy engine" in res.json()["detail"].lower()
    db_session.refresh(req_auto)
    assert req_auto.status == "PENDING"
    assert req_auto.reviewer is None

    # Verify zero execution records or audit logs created by all rejected attempts above
    exec_count_rejected = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.governance_request_id.in_([req_none_1.id, req_auto.id]))
        .count()
    )
    assert exec_count_rejected == 0

    # 8. Already APPROVED policy-engine request remains unchanged after a human decision attempt
    for sign_off in ["NONE", "AUTOMATED"]:
        req_policy = GovernanceApprovalRequest(
            id=f"REQ-POLICY-{sign_off}-{uuid.uuid4().hex[:6]}",
            organization_id=org.id,
            incident_id=f"INC-POL-{uuid.uuid4().hex[:6]}",
            service_name="payment-gateway",
            remediation_plan_id="REM-POLICY",
            action_title=f"Policy Action {sign_off}",
            sign_off_level=sign_off,
            status="APPROVED",
            reviewer="ROOTGUARD_POLICY_ENGINE (AUTOMATED)",
            justification="Policy engine pre-approved execution.",
        )
        db_session.add(req_policy)
        db_session.commit()
        db_session.refresh(req_policy)

        orig_created_at = req_policy.created_at
        orig_reviewer = req_policy.reviewer
        orig_justification = req_policy.justification
        orig_status = req_policy.status

        # Attempt to overwrite with human decision (e.g. SRE manager or Admin)
        res_overwrite = client.post(
            f"/api/v1/governance/requests/{req_policy.id}/decision",
            json={"decision": "APPROVE", "reviewer": "Human Overwrite Attempt", "justification": "Mutated"},
            headers=headers_sre_mgr,
        )
        assert res_overwrite.status_code == 403
        assert "policy engine" in res_overwrite.json()["detail"].lower()

        # Re-attempt with superuser REJECT
        res_su_overwrite = client.post(
            f"/api/v1/governance/requests/{req_policy.id}/decision",
            json={"decision": "REJECT", "reviewer": "Superuser Overwrite"},
            headers=headers_su,
        )
        assert res_su_overwrite.status_code == 403
        assert "policy engine" in res_su_overwrite.json()["detail"].lower()

        # Verify state is completely unchanged
        db_session.refresh(req_policy)
        assert req_policy.status == orig_status == "APPROVED"
        assert req_policy.reviewer == orig_reviewer == "ROOTGUARD_POLICY_ENGINE (AUTOMATED)"
        assert req_policy.justification == orig_justification == "Policy engine pre-approved execution."
        assert req_policy.created_at == orig_created_at

        # Verify zero execution records or audit logs created
        exec_count = (
            db_session.query(RemediationExecutionRecord)
            .filter(RemediationExecutionRecord.governance_request_id == req_policy.id)
            .count()
        )
        assert exec_count == 0

    # 9. Already REJECTED request retains existing idempotent behaviour
    req_rej = GovernanceApprovalRequest(
        id=f"REQ-REJ-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9043",
        service_name="payment-gateway",
        remediation_plan_id="REM-REJ",
        action_title="Manual Recycle Action",
        sign_off_level="SRE_MANAGER",
        status="PENDING",
    )
    db_session.add(req_rej)
    db_session.commit()

    # Initial authorized REJECT
    res_rej1 = client.post(
        f"/api/v1/governance/requests/{req_rej.id}/decision",
        json={"decision": "REJECT", "reviewer": "SRE Manager", "justification": "Too risky"},
        headers=headers_sre_mgr,
    )
    assert res_rej1.status_code == 200
    assert res_rej1.json()["status"] == "REJECTED"

    db_session.refresh(req_rej)
    assert req_rej.status == "REJECTED"

    audit_count_before = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == org.id)
        .count()
    )

    # Idempotent secondary decision attempt on already REJECTED request
    res_rej2 = client.post(
        f"/api/v1/governance/requests/{req_rej.id}/decision",
        json={"decision": "REJECT", "reviewer": "SRE Manager Attempt 2"},
        headers=headers_sre_mgr,
    )
    assert res_rej2.status_code == 200
    assert res_rej2.json()["status"] == "REJECTED"

    audit_count_after = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == org.id)
        .count()
    )
    assert audit_count_after == audit_count_before  # No duplicate audit log

    # 10. Human-supplied policy-engine reviewer identity cannot be forged
    req_forge = GovernanceApprovalRequest(
        id=f"REQ-FORGE-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9044",
        service_name="payment-gateway",
        remediation_plan_id="REM-FORGE",
        action_title="Legitimate SRE Action",
        sign_off_level="SRE_MANAGER",
        status="PENDING",
    )
    db_session.add(req_forge)
    db_session.commit()

    res_forge = client.post(
        f"/api/v1/governance/requests/{req_forge.id}/decision",
        json={
            "decision": "APPROVE",
            "reviewer": "ROOTGUARD_POLICY_ENGINE (AUTOMATED)",
            "justification": "Attempting to spoof engine identity",
        },
        headers=headers_sre_mgr,
    )
    assert res_forge.status_code == 200
    assert res_forge.json()["status"] == "APPROVED"
    # Identity is sanitized to user email, preventing impersonation of policy engine
    assert res_forge.json()["reviewer"] == user_sre_mgr.email
    assert "ROOTGUARD_POLICY_ENGINE" not in res_forge.json()["reviewer"]

    db_session.refresh(req_forge)
    assert req_forge.reviewer == user_sre_mgr.email


def test_telemetry_worker_automatic_policy_engine_approval(db_session: Session, monkeypatch):
    """Test Component A: Telemetry worker automatically approves NONE and AUTOMATED requests with HMAC audit log."""
    from datetime import datetime, timezone
    import asyncio
    from unittest.mock import AsyncMock
    from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
    from app.models.identity import Organization
    from app.models.project_management import Service, BusinessFlow, Environment, Project
    from app.models.remediation import RemediationExecutionRecord
    from app.models.telemetry import TelemetryEvent, TelemetrySource
    from app.models.telemetry_job import TelemetryJobRecord
    from app.schemas.ai import (
        ActionRiskLevel,
        ActionTimeHorizon,
        ActionType,
        ApprovalLevel,
        ExecutionMode,
        FaultCategory,
        PlanRiskAssessment,
        RemediationAction,
        RemediationPlan,
        RollbackStrategy,
        StructuredVerificationCriteria,
    )
    from app.services.audit_chain import AuditChainService
    from app.workers.telemetry_worker import process_telemetry_closed_loop

    # Intercept worker queue dispatch
    mock_dispatch = AsyncMock(return_value=True)
    monkeypatch.setattr(
        "app.workers.remediation_worker.process_remediation_execution_closed_loop",
        mock_dispatch,
    )

    org = Organization(name="Auto Worker Org", slug=f"autoworker-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    source = TelemetrySource(name="Worker Prometheus", organization_id=org.id, source_type="PROMETHEUS")
    db_session.add(source)
    db_session.commit()

    prj = Project(name="Auto Project", organization_id=org.id)
    db_session.add(prj)
    db_session.commit()
    env = Environment(name="Production", project_id=prj.id)
    db_session.add(env)
    db_session.commit()
    flow = BusinessFlow(name="Checkout Flow", environment_id=env.id, is_active=True)
    db_session.add(flow)
    db_session.commit()
    svc = Service(name="checkout-service", environment_id=env.id)
    db_session.add(svc)
    db_session.commit()

    # 1. Test event with evaluated ApprovalLevel.NONE (high latency to trigger incident generation)
    event_none = TelemetryEvent(
        organization_id=org.id,
        source_id=source.id,
        service_id=svc.id,
        business_flow_id=flow.id,
        event_type="METRIC",
        metric_name="http_latency",
        latency_ms=1250.0,
        status_code=500,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_none)
    db_session.commit()

    mock_action_none = RemediationAction(
        action_id="RM-0001",
        action_type=ActionType.CONFIGURATION,
        time_horizon=ActionTimeHorizon.IMMEDIATE,
        execution_order=1,
        priority_rank=1,
        title="Adjust Connection Buffer",
        description="Buffer adjustment",
        target_component="checkout-service",
        fault_category=FaultCategory.LATENCY_SPIKE,
        risk_level=ActionRiskLevel.LOW,
        approval_level=ApprovalLevel.NONE,
        estimated_duration_minutes=2.0,
        required_teams=["SRE"],
        dependencies=[],
        rollback_procedure="Revert buffer",
        safety_preconditions=[],
        verification_criteria=StructuredVerificationCriteria(metric="latency", comparison="<", expected_value=150.0),
        expected_health_gain=10.0,
        expected_service_improvement="Stable",
    )
    mock_plan_none = RemediationPlan(
        plan_id=uuid.uuid4(),
        reasoning_id=uuid.uuid4(),
        incident_id=uuid.uuid4(),
        service_id=uuid.uuid4(),
        context_hash="hash123",
        generated_at=datetime.now(timezone.utc),
        execution_mode=ExecutionMode.AUTOMATED,
        matched_playbook="LATENCY_SPIKE",
        playbook_confidence=95.0,
        primary_fault_category=FaultCategory.LATENCY_SPIKE,
        target_service_name="checkout-service",
        immediate_actions=[mock_action_none],
        rollback_strategy=RollbackStrategy(
            strategy_name="default",
            estimated_rollback_duration_minutes=5.0,
            data_safety_impact="NONE",
        ),
        risk_assessment=PlanRiskAssessment(
            overall_plan_risk=ActionRiskLevel.LOW,
            highest_risk_action_id="RM-0001",
            blast_radius_risk_score=10.0,
            requires_maintenance_window=False,
            risk_mitigation_notes="",
        ),
        total_actions=1,
        immediate_actions_count=1,
        short_term_actions_count=0,
        long_term_actions_count=0,
        estimated_total_duration_minutes=2.0,
        highest_priority=1,
        highest_risk=ActionRiskLevel.LOW,
        overall_plan_confidence=95.0,
        planning_duration_ms=50.0,
        planned_at=datetime.now(timezone.utc),
    )

    monkeypatch.setattr(
        "app.services.remediation_planner.RemediationPlannerService.generate_remediation_plan",
        lambda self, *args, **kwargs: mock_plan_none,
    )

    success = asyncio.run(process_telemetry_closed_loop({}, str(event_none.id), str(org.id), db=db_session))
    assert success is True

    # Verify GovernanceApprovalRequest
    job = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_none.id).first()
    assert job is not None
    assert job.governance_request_id is not None

    gov = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == job.governance_request_id).first()
    assert gov is not None
    assert gov.sign_off_level == "NONE"
    assert gov.status == "APPROVED"
    assert gov.reviewer == "ROOTGUARD_POLICY_ENGINE (AUTOMATED)"
    assert "Automatic policy-engine approval" in gov.justification

    # Verify RemediationExecutionRecord was created in PENDING status in same transaction
    exec_rec = db_session.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.governance_request_id == gov.id).first()
    assert exec_rec is not None
    assert exec_rec.status == "PENDING"
    assert exec_rec.organization_id == org.id

    # Verify Audit Log was appended and cryptographically signed
    audit = (
        db_session.query(GovernanceAuditLog)
        .filter(
            GovernanceAuditLog.organization_id == org.id,
            GovernanceAuditLog.event_type == "DECISION_APPROVED",
        )
        .first()
    )
    assert audit is not None
    assert audit.actor == "ROOTGUARD_POLICY_ENGINE (AUTOMATED)"
    assert audit.hmac_signature is not None

    # Verify cryptographic audit chain integrity
    verify_resp = AuditChainService.verify_organization_chain(db_session, org.id)
    assert verify_resp.chain_valid is True


