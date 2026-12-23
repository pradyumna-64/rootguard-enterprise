"""Integration tests for Multi-Tenant Security & Organization Data Isolation (Sprint F5.11.2)."""

import uuid
from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.incident import IncidentRecord
from app.models.project_management import BusinessFlow, Environment, Project, Service


def setup_user_and_org(client: TestClient, db: Session, org_name: str) -> tuple[str, str, User, Organization]:
    """Helper to create user, org, membership, role and return (token, org_id_str, user, org)."""
    email = f"user_{uuid.uuid4().hex[:6]}@enterprise.io"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SecurePassword123!", "full_name": "Tenant User"},
    )
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    token = login_resp.json()["access_token"]

    user = db.query(User).filter(User.email == email).first()
    org = Organization(name=org_name, slug=f"slug-{uuid.uuid4().hex[:6]}")
    db.add(org)
    db.commit()
    db.refresh(org)

    role = Role(name="Owner", code="owner", organization_id=org.id)
    db.add(role)
    db.commit()
    db.refresh(role)

    mem = OrganizationMember(user_id=user.id, organization_id=org.id, role_id=role.id)
    db.add(mem)
    db.commit()

    return token, str(org.id), user, org


def test_incident_record_cross_tenant_isolation(client: TestClient, db_session: Session):
    """Test 1: Org B user cannot view or access Org A incident records."""
    token_a, org_a_id, _, org_a = setup_user_and_org(client, db_session, "Org A")
    token_b, org_b_id, _, org_b = setup_user_and_org(client, db_session, "Org B")

    # Create incident in Org A
    inc_a = IncidentRecord(
        id=f"INC-TEST-ORG-A-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        service_name="payment-gateway",
        title="Org A Payment Gateway Incident",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc_a)
    db_session.commit()

    # User A lists incidents -> sees inc_a
    headers_a = {"Authorization": f"Bearer {token_a}"}
    res_a = client.get("/api/v1/incidents", headers=headers_a)
    assert res_a.status_code == 200
    ids_a = [i["id"] for i in res_a.json()]
    assert inc_a.id in ids_a

    # User B lists incidents -> does NOT see inc_a
    headers_b = {"Authorization": f"Bearer {token_b}"}
    res_b = client.get("/api/v1/incidents", headers=headers_b)
    assert res_b.status_code == 200
    ids_b = [i["id"] for i in res_b.json()]
    assert inc_a.id not in ids_b

    # User B directly queries GET /incidents/{inc_a.id} -> returns 404
    res_single_b = client.get(f"/api/v1/incidents/{inc_a.id}", headers=headers_b)
    assert res_single_b.status_code == 404


def test_governance_approval_cross_tenant_isolation(client: TestClient, db_session: Session):
    """Test 2: Org B user cannot view Org A governance approval requests."""
    token_a, _, _, org_a = setup_user_and_org(client, db_session, "Org A Gov")
    token_b, _, _, org_b = setup_user_and_org(client, db_session, "Org B Gov")

    req_a = GovernanceApprovalRequest(
        id=f"REQ-TEST-ORG-A-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        incident_id="INC-ORG-A",
        remediation_plan_id="REM-ORG-A",
        action_title="Recycle Org A Pool",
        status="PENDING",
    )
    db_session.add(req_a)
    db_session.commit()

    headers_b = {"Authorization": f"Bearer {token_b}"}
    res_b = client.get("/api/v1/governance/requests", headers=headers_b)
    assert res_b.status_code == 200
    ids_b = [r["id"] for r in res_b.json()]
    assert req_a.id not in ids_b


def test_governance_audit_log_cross_tenant_isolation(client: TestClient, db_session: Session):
    """Test 3: Org B user cannot view Org A governance audit log events."""
    token_a, _, _, org_a = setup_user_and_org(client, db_session, "Org A Audit")
    token_b, _, _, org_b = setup_user_and_org(client, db_session, "Org B Audit")

    log_a = GovernanceAuditLog(
        id=f"AUD-TEST-ORG-A-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        event_type="APPROVAL_REQUESTED",
        incident_id="INC-ORG-A",
        actor="Org A Engine",
        description="Org A Audit Event",
    )
    db_session.add(log_a)
    db_session.commit()

    headers_b = {"Authorization": f"Bearer {token_b}"}
    res_b = client.get("/api/v1/governance/audit-logs", headers=headers_b)
    assert res_b.status_code == 200
    ids_b = [l["id"] for l in res_b.json()]
    assert log_a.id not in ids_b


def test_user_without_organization_membership_returns_403(client: TestClient, db_session: Session):
    """Test 4: Authenticated user with no workspace organization membership receives HTTP 403."""
    from app.core.security import get_password_hash
    email = f"no_org_user_{uuid.uuid4().hex[:6]}@enterprise.io"
    unassigned_user = User(
        email=email,
        hashed_password=get_password_hash("SecurePassword123!"),
        full_name="No Org User",
    )
    db_session.add(unassigned_user)
    db_session.commit()

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    res_inc = client.get("/api/v1/incidents", headers=headers)
    assert res_inc.status_code == 403
    assert "no workspace organization membership" in res_inc.json()["detail"].lower()

    res_gov = client.get("/api/v1/governance/requests", headers=headers)
    assert res_gov.status_code == 403


def test_incident_patch_tenant_isolation(client: TestClient, db_session: Session):
    """Test 5: Org B user cannot PATCH status or severity of Org A incidents."""
    token_a, _, _, org_a = setup_user_and_org(client, db_session, "Org A Patch")
    token_b, _, _, org_b = setup_user_and_org(client, db_session, "Org B Patch")

    inc_a = IncidentRecord(
        id=f"INC-PATCH-A-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        service_name="auth-service",
        title="Org A Patch Test",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc_a)
    db_session.commit()

    headers_b = {"Authorization": f"Bearer {token_b}"}
    res_status = client.patch(f"/api/v1/incidents/{inc_a.id}/status", headers=headers_b, json={"status": "RESOLVED"})
    assert res_status.status_code == 404

    res_sev = client.patch(f"/api/v1/incidents/{inc_a.id}/severity", headers=headers_b, json={"severity": "CRITICAL"})
    assert res_sev.status_code == 404


def test_ai_event_tenant_attribution_authoritative(client: TestClient, db_session: Session, monkeypatch):
    """RG-TEN-001 Case A: AI event organizationId strictly matches incident's organization, never org-enterprise-default."""
    from unittest.mock import AsyncMock

    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    token_a, org_a_id, user_a, org_a = setup_user_and_org(client, db_session, "Org A AI Attribution")

    inc_a = IncidentRecord(
        id=f"INC-AI-ATTR-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        service_name="payment-gateway",
        title="Org A Database Congestion",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc_a)
    db_session.commit()

    headers_a = {"Authorization": f"Bearer {token_a}"}

    # 1. RCA Analysis event
    res_rca = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers_a,
        json={"incident_id": inc_a.id, "service_name": "payment-gateway"},
    )
    assert res_rca.status_code == 200
    assert mock_pub.called
    rca_event = mock_pub.call_args[0][0]
    assert rca_event.organizationId == str(org_a.id)
    assert rca_event.organizationId != "org-enterprise-default"
    assert rca_event.payload["incident_id"] == inc_a.id

    mock_pub.reset_mock()

    # 2. Remediation Planning event
    res_plan = client.post(
        "/api/v1/ai/remediation/plan",
        headers=headers_a,
        json={"incident_id": inc_a.id},
    )
    assert res_plan.status_code == 200
    assert mock_pub.called
    plan_event = mock_pub.call_args[0][0]
    assert plan_event.organizationId == str(org_a.id)
    assert plan_event.organizationId != "org-enterprise-default"
    assert plan_event.payload["incident_id"] == inc_a.id


def test_ai_endpoints_cross_tenant_isolation(client: TestClient, db_session: Session, monkeypatch):
    """RG-TEN-001 Case B: User from Org B cannot run AI reasoning or planning on Org A incidents -> 404, 0 events."""
    from unittest.mock import AsyncMock

    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    token_a, org_a_id, _, org_a = setup_user_and_org(client, db_session, "Org A Incident Owner")
    token_b, org_b_id, _, org_b = setup_user_and_org(client, db_session, "Org B Attacker")

    inc_a = IncidentRecord(
        id=f"INC-CROSS-A-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        service_name="auth-service",
        title="Org A Private Incident",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc_a)
    db_session.commit()

    headers_b = {"Authorization": f"Bearer {token_b}"}

    # User B requests RCA on Org A incident -> 404
    res_rca = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers_b,
        json={"incident_id": inc_a.id, "service_name": "auth-service"},
    )
    assert res_rca.status_code == 404
    assert mock_pub.call_count == 0

    # User B requests Plan on Org A incident -> 404
    res_plan = client.post(
        "/api/v1/ai/remediation/plan",
        headers=headers_b,
        json={"incident_id": inc_a.id},
    )
    assert res_plan.status_code == 404
    assert mock_pub.call_count == 0


def test_ai_multi_organization_user_resolves_exact_incident_organization(client: TestClient, db_session: Session, monkeypatch):
    """RG-TEN-001 Case C: Multi-org user (Org 1, Org 2) accessing Org 2 incident routes event to Org 2, not memberships[0]."""
    from unittest.mock import AsyncMock

    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    # Setup User in Org 1 (first membership)
    token_user, org_1_id, user, org_1 = setup_user_and_org(client, db_session, "Org 1 Primary")

    # Add second membership in Org 2
    org_2 = Organization(name="Org 2 Secondary", slug=f"slug-{uuid.uuid4().hex[:6]}")
    db_session.add(org_2)
    db_session.commit()
    db_session.refresh(org_2)

    role_2 = Role(name="Owner", code="owner", organization_id=org_2.id)
    db_session.add(role_2)
    db_session.commit()
    db_session.refresh(role_2)

    mem_2 = OrganizationMember(user_id=user.id, organization_id=org_2.id, role_id=role_2.id)
    db_session.add(mem_2)
    db_session.commit()
    db_session.refresh(user)

    # Verify user has multiple memberships and memberships[0] is NOT Org 2
    assert len(user.memberships) >= 2
    assert user.memberships[0].organization_id != org_2.id
    assert any(m.organization_id == org_2.id for m in user.memberships)

    # Create an incident in Org 2
    inc_2 = IncidentRecord(
        id=f"INC-ORG2-{uuid.uuid4().hex[:6]}",
        organization_id=org_2.id,
        service_name="payment-gateway",
        title="Org 2 Incident",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc_2)
    db_session.commit()

    headers = {"Authorization": f"Bearer {token_user}"}

    # Trigger RCA on Org 2 incident
    res_rca = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers,
        json={"incident_id": inc_2.id, "service_name": "payment-gateway"},
    )
    assert res_rca.status_code == 200
    assert mock_pub.called
    event = mock_pub.call_args[0][0]
    # Critical assertion: Event must route to Org 2, NOT memberships[0] (Org 1)
    assert event.organizationId == str(org_2.id)
    assert event.organizationId != str(org_1.id)
    assert event.organizationId != "org-enterprise-default"


def test_ai_user_without_organization_membership_rejected_with_403(client: TestClient, db_session: Session, monkeypatch):
    """RG-TEN-001 Case D: Authenticated user without organization membership receives HTTP 403, 0 events published."""
    from unittest.mock import AsyncMock
    from app.core.security import get_password_hash

    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)

    email = f"no_membership_ai_{uuid.uuid4().hex[:6]}@enterprise.io"
    user_no_org = User(
        email=email,
        hashed_password=get_password_hash("SecurePassword123!"),
        full_name="No Membership User",
    )
    db_session.add(user_no_org)
    db_session.commit()

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    res_rca = client.post(
        "/api/v1/ai/reasoning/analyze",
        headers=headers,
        json={"incident_id": "INC-ANY", "service_name": "payment-gateway"},
    )
    assert res_rca.status_code == 403
    assert "no workspace organization membership" in res_rca.json()["detail"].lower()
    assert mock_pub.call_count == 0

    res_plan = client.post(
        "/api/v1/ai/remediation/plan",
        headers=headers,
        json={"incident_id": "INC-ANY"},
    )
    assert res_plan.status_code == 403
    assert "no workspace organization membership" in res_plan.json()["detail"].lower()
    assert mock_pub.call_count == 0


def test_stream_events_missing_organization_id_returns_403(client: TestClient, db_session: Session):
    """RG-TEN-001 Case E: Authenticated user attempting SSE stream without organization_id receives HTTP 403."""
    token, org_id, user, org = setup_user_and_org(client, db_session, "Org Stream Missing Param")
    headers = {"Authorization": f"Bearer {token}"}

    res = client.get("/api/v1/events/stream", headers=headers)
    assert res.status_code == 403
    assert "organization_id query parameter is required" in res.json()["detail"]


def test_stream_events_unauthorized_organization_returns_403(client: TestClient, db_session: Session):
    """RG-TEN-001 Case F: User in Org A attempting to subscribe to Org B's SSE stream receives HTTP 403."""
    token_a, org_a_id, user_a, org_a = setup_user_and_org(client, db_session, "Org A SSE")
    token_b, org_b_id, user_b, org_b = setup_user_and_org(client, db_session, "Org B SSE")

    headers_a = {"Authorization": f"Bearer {token_a}"}

    res = client.get(f"/api/v1/events/stream?organization_id={org_b_id}", headers=headers_a)
    assert res.status_code == 403
    assert "not authorized for requested organization stream" in res.json()["detail"].lower()


def test_stream_events_user_without_memberships_returns_403(client: TestClient, db_session: Session):
    """RG-TEN-001 Case G: Authenticated user without any organization membership receives HTTP 403 when requesting stream."""
    from app.core.security import get_password_hash
    email = f"no_mem_stream_{uuid.uuid4().hex[:6]}@enterprise.io"
    user_no_org = User(
        email=email,
        hashed_password=get_password_hash("SecurePassword123!"),
        full_name="No Mem Stream User",
    )
    db_session.add(user_no_org)
    db_session.commit()

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    res = client.get(f"/api/v1/events/stream?organization_id={uuid.uuid4()}", headers=headers)
    assert res.status_code == 403
    assert "no workspace organization membership" in res.json()["detail"].lower()


@pytest.mark.anyio
async def test_stream_events_multi_org_user_explicit_organization_subscription(client: TestClient, db_session: Session):
    """RG-TEN-001 Case H: Multi-org user can connect to secondary organization stream, rejecting unauthorized 3rd org."""
    from app.api.v1.events import stream_events

    token_user, org_1_id, user, org_1 = setup_user_and_org(client, db_session, "Org 1 SSE Primary")

    # Add second membership in Org 2
    org_2 = Organization(name="Org 2 SSE Secondary", slug=f"slug-{uuid.uuid4().hex[:6]}")
    db_session.add(org_2)
    db_session.commit()
    db_session.refresh(org_2)

    role_2 = Role(name="Owner", code="owner", organization_id=org_2.id)
    db_session.add(role_2)
    db_session.commit()
    db_session.refresh(role_2)

    mem_2 = OrganizationMember(user_id=user.id, organization_id=org_2.id, role_id=role_2.id)
    db_session.add(mem_2)
    db_session.commit()
    db_session.refresh(user)

    # Create unassociated Org 3
    org_3 = Organization(name="Org 3 SSE Unassociated", slug=f"slug-{uuid.uuid4().hex[:6]}")
    db_session.add(org_3)
    db_session.commit()

    # 1. Connecting to Org 2 (secondary membership) succeeds with 200 and initial SSE handshake
    resp = await stream_events(
        organization_id=str(org_2.id),
        last_event_id=None,
        current_user=user,
        db=db_session,
    )
    assert resp.status_code == 200
    assert resp.media_type == "text/event-stream"
    gen = resp.body_iterator
    first_chunk = await gen.__anext__()
    assert ": connected" in first_chunk
    await gen.aclose()

    # 2. Connecting to Org 3 (unauthorized) returns 403 via HTTP client
    headers = {"Authorization": f"Bearer {token_user}"}
    res_org3 = client.get(f"/api/v1/events/stream?organization_id={org_3.id}", headers=headers)
    assert res_org3.status_code == 403
    assert "not authorized for requested organization stream" in res_org3.json()["detail"].lower()


@pytest.mark.anyio
async def test_stream_events_cross_organization_event_isolation():
    """RG-TEN-001 Case I: Events published to Org A are never delivered to Org B's event subscription."""
    from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
    from app.services.event_publisher import get_event_publisher

    publisher = get_event_publisher()
    org_a = f"org-iso-a-{uuid.uuid4().hex[:6]}"
    org_b = f"org-iso-b-{uuid.uuid4().hex[:6]}"

    queue_a = await publisher.subscribe(org_a)
    queue_b = await publisher.subscribe(org_b)

    # Publish event strictly to Org A
    evt_a = RootGuardEventEnvelope(
        eventId=f"evt-a-{uuid.uuid4().hex[:6]}",
        eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
        entityType="INCIDENT",
        entityId="inc-iso-001",
        organizationId=org_a,
        payload={"status": "INVESTIGATING"},
    )
    await publisher.publish_event(evt_a)

    # Queue A receives event A
    rec_a = await queue_a.get()
    assert rec_a.eventId == evt_a.eventId
    assert rec_a.organizationId == org_a

    # Queue B has 0 events and is completely empty
    assert queue_b.empty()

    # Publish event strictly to Org B
    evt_b = RootGuardEventEnvelope(
        eventId=f"evt-b-{uuid.uuid4().hex[:6]}",
        eventType=RootGuardEventType.SERVICE_HEALTH_DEGRADED,
        entityType="SERVICE",
        entityId="svc-iso-002",
        organizationId=org_b,
        payload={"health": "DEGRADED"},
    )
    await publisher.publish_event(evt_b)

    rec_b = await queue_b.get()
    assert rec_b.eventId == evt_b.eventId
    assert rec_b.organizationId == org_b

    # Queue A has 0 events remaining
    assert queue_a.empty()

    publisher.unsubscribe(org_a, queue_a)
    publisher.unsubscribe(org_b, queue_b)


@pytest.mark.anyio
async def test_stream_events_replay_scoped_strictly_to_requested_organization():
    """RG-TEN-001 Case J: Replay events are strictly isolated by organizationId and cannot leak across tenants."""
    from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
    from app.services.event_publisher import get_event_publisher

    publisher = get_event_publisher()
    org_x = f"org-replay-x-{uuid.uuid4().hex[:6]}"
    org_y = f"org-replay-y-{uuid.uuid4().hex[:6]}"

    # Publish 2 events in Org X
    evt_x1 = RootGuardEventEnvelope(
        eventId=f"evt-x-1-{uuid.uuid4().hex[:4]}",
        eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
        entityType="INCIDENT",
        entityId="inc-x",
        organizationId=org_x,
        payload={"status": "OPEN"},
    )
    evt_x2 = RootGuardEventEnvelope(
        eventId=f"evt-x-2-{uuid.uuid4().hex[:4]}",
        eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
        entityType="INCIDENT",
        entityId="inc-x",
        organizationId=org_x,
        payload={"status": "INVESTIGATING"},
    )
    await publisher.publish_event(evt_x1)
    await publisher.publish_event(evt_x2)

    # Publish 1 event in Org Y
    evt_y1 = RootGuardEventEnvelope(
        eventId=f"evt-y-1-{uuid.uuid4().hex[:4]}",
        eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
        entityType="INCIDENT",
        entityId="inc-y",
        organizationId=org_y,
        payload={"status": "OPEN"},
    )
    await publisher.publish_event(evt_y1)

    # Replay for Org X after evt_x1 returns only evt_x2 (Org X only)
    replays_x = await publisher.get_replay_events_after(org_x, evt_x1.eventId)
    assert len(replays_x) == 1
    assert replays_x[0].eventId == evt_x2.eventId
    assert replays_x[0].organizationId == org_x

    # Replay for Org Y using an Org X eventId as cursor returns nothing from Org X
    replays_y = await publisher.get_replay_events_after(org_y, evt_x1.eventId)
    assert all(r.organizationId == org_y for r in replays_y)
    assert not any(r.organizationId == org_x for r in replays_y)


# --- RG-TEN-002 Stage 2A: Core Telemetry Ownership Validation Tests ---

def setup_telemetry_tenant_fixture(client: TestClient, db: Session, name: str) -> dict:
    """Helper to provision a dedicated tenant with Projects, Environments, Services, Flows, and Sources."""
    from app.models.telemetry import TelemetrySource
    email = f"telem_{uuid.uuid4().hex[:6]}@enterprise.io"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SecurePassword123!", "full_name": name},
    )
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    token = login_resp.json()["access_token"]
    user = db.query(User).filter(User.email == email).first()
    org = user.memberships[0].organization

    project = Project(organization_id=org.id, name=f"{name} Project")
    db.add(project)
    db.commit()
    db.refresh(project)

    env1 = Environment(project_id=project.id, name="Production", environment_type="PROD")
    env2 = Environment(project_id=project.id, name="Staging", environment_type="STAGING")
    db.add_all([env1, env2])
    db.commit()
    db.refresh(env1)
    db.refresh(env2)

    svc = Service(
        environment_id=env1.id,
        name=f"{name} Service",
        service_type="MICROSERVICE",
        criticality="HIGH",
    )
    db.add(svc)
    db.commit()
    db.refresh(svc)

    flow1 = BusinessFlow(
        environment_id=env1.id,
        name=f"{name} Flow Prod",
    )
    flow2 = BusinessFlow(
        environment_id=env2.id,
        name=f"{name} Flow Staging",
    )
    db.add_all([flow1, flow2])
    db.commit()
    db.refresh(flow1)
    db.refresh(flow2)

    source_active = TelemetrySource(
        organization_id=org.id,
        name=f"{name} Active Source",
        source_type="OTLP",
        is_active=True,
    )
    source_inactive = TelemetrySource(
        organization_id=org.id,
        name=f"{name} Inactive Source",
        source_type="OTLP",
        is_active=False,
    )
    db.add_all([source_active, source_inactive])
    db.commit()
    db.refresh(source_active)
    db.refresh(source_inactive)

    return {
        "token": token,
        "user": user,
        "org": org,
        "project": project,
        "env1": env1,
        "env2": env2,
        "service": svc,
        "flow1": flow1,
        "flow2": flow2,
        "source_active": source_active,
        "source_inactive": source_inactive,
    }


def test_telemetry_org_a_submits_own_service_accepted(client: TestClient, db_session: Session):
    """RG-TEN-002 Scenario 1: Organization A submits its own service — accepted (HTTP 202)."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "TenantA_S1")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    payload = {
        "source_id": str(tenant_a["source_active"].id),
        "service_id": str(tenant_a["service"].id),
        "business_flow_id": str(tenant_a["flow1"].id),
        "event_type": "METRIC",
        "metric_name": "http_requests_total",
        "metric_value": 1.0,
        "latency_ms": 120.0,
        "error_count": 0,
        "request_count": 1,
        "status_code": 200,
        "trace_id": f"tr-{uuid.uuid4().hex[:6]}",
        "span_id": f"sp-{uuid.uuid4().hex[:6]}",
    }
    res = client.post("/api/v1/telemetry/ingest", json=payload, headers=headers_a)
    assert res.status_code == 202
    data = res.json()
    assert data["status"] == "ACCEPTED"
    assert "event_id" in data


def test_telemetry_org_a_submits_org_b_service_rejected(client: TestClient, db_session: Session):
    """RG-TEN-002 Scenario 2: Organization A submits Organization B's service — rejected with HTTP 403."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "TenantA_S2")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "TenantB_S2")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    payload = {
        "source_id": str(tenant_a["source_active"].id),
        "service_id": str(tenant_b["service"].id),
        "business_flow_id": str(tenant_a["flow1"].id),
        "event_type": "METRIC",
        "metric_name": "http_requests_total",
        "latency_ms": 120.0,
    }
    res = client.post("/api/v1/telemetry/ingest", json=payload, headers=headers_a)
    assert res.status_code == 403
    assert "does not belong to organization" in res.json()["detail"]


def test_telemetry_nonexistent_service_unknown_service_preserved(client: TestClient, db_session: Session):
    """RG-TEN-002 Scenario 3: Nonexistent service — existing UNKNOWN_SERVICE DLQ behavior preserved."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "TenantA_S3")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}
    fake_service_id = str(uuid.uuid4())

    payload = {
        "source_id": str(tenant_a["source_active"].id),
        "service_id": fake_service_id,
        "business_flow_id": str(tenant_a["flow1"].id),
        "event_type": "METRIC",
        "metric_name": "http_requests_total",
        "latency_ms": 120.0,
    }
    res = client.post("/api/v1/telemetry/ingest", json=payload, headers=headers_a)
    assert res.status_code == 202
    data = res.json()
    assert data["status"] == "REJECTED_DLQ"
    assert data["validation_rule_code"] == "UNKNOWN_SERVICE"
    assert "not found in database" in data["message"]


def test_telemetry_org_a_submits_own_active_source_accepted(client: TestClient, db_session: Session):
    """RG-TEN-002 Scenario 4: Organization A submits its own active source — accepted."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "TenantA_S4")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    payload = {
        "source_id": str(tenant_a["source_active"].id),
        "service_id": str(tenant_a["service"].id),
        "business_flow_id": str(tenant_a["flow1"].id),
        "event_type": "METRIC",
        "metric_name": "cpu_utilization",
        "latency_ms": 45.0,
    }
    res = client.post("/api/v1/telemetry/ingest", json=payload, headers=headers_a)
    assert res.status_code == 202
    assert res.json()["status"] == "ACCEPTED"


def test_telemetry_org_a_submits_org_b_active_source_rejected(client: TestClient, db_session: Session):
    """RG-TEN-002 Scenario 5: Organization A submits Organization B's active source — rejected with HTTP 403."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "TenantA_S5")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "TenantB_S5")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    payload = {
        "source_id": str(tenant_b["source_active"].id),
        "service_id": str(tenant_a["service"].id),
        "business_flow_id": str(tenant_a["flow1"].id),
        "event_type": "METRIC",
        "metric_name": "cpu_utilization",
        "latency_ms": 45.0,
    }
    res = client.post("/api/v1/telemetry/ingest", json=payload, headers=headers_a)
    assert res.status_code == 403
    assert "does not belong to organization" in res.json()["detail"]


def test_telemetry_inactive_source_dlq_preserved(client: TestClient, db_session: Session):
    """RG-TEN-002 Scenario 6: Inactive source — existing DLQ behavior preserved."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "TenantA_S6")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    payload = {
        "source_id": str(tenant_a["source_inactive"].id),
        "service_id": str(tenant_a["service"].id),
        "business_flow_id": str(tenant_a["flow1"].id),
        "event_type": "METRIC",
        "metric_name": "cpu_utilization",
        "latency_ms": 45.0,
    }
    res = client.post("/api/v1/telemetry/ingest", json=payload, headers=headers_a)
    assert res.status_code == 202
    data = res.json()
    assert data["status"] == "REJECTED_DLQ"
    assert data["validation_rule_code"] == "MALFORMED_PAYLOAD"
    assert "inactive" in data["message"].lower() or "disabled" in data["message"].lower()


def test_telemetry_service_and_business_flow_same_environment_accepted(client: TestClient, db_session: Session):
    """RG-TEN-002 Scenario 7: Service and business flow belong to same environment — accepted."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "TenantA_S7")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    # Case A: Explicit same environment flow
    payload_explicit = {
        "source_id": str(tenant_a["source_active"].id),
        "service_id": str(tenant_a["service"].id),
        "business_flow_id": str(tenant_a["flow1"].id),
        "event_type": "METRIC",
        "metric_name": "memory_utilization",
        "latency_ms": 80.0,
    }
    res_exp = client.post("/api/v1/telemetry/ingest", json=payload_explicit, headers=headers_a)
    assert res_exp.status_code == 202
    assert res_exp.json()["status"] == "ACCEPTED"

    # Case B: Omitted business flow ID (automatic resolution to environment flow)
    payload_auto = {
        "source_id": str(tenant_a["source_active"].id),
        "service_id": str(tenant_a["service"].id),
        "event_type": "METRIC",
        "metric_name": "memory_utilization_auto",
        "latency_ms": 85.0,
    }
    res_auto = client.post("/api/v1/telemetry/ingest", json=payload_auto, headers=headers_a)
    assert res_auto.status_code == 202
    assert res_auto.json()["status"] == "ACCEPTED"


def test_telemetry_business_flow_different_environment_rejected(client: TestClient, db_session: Session):
    """RG-TEN-002 Scenario 8: Business flow belongs to another environment / tenant — rejected."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "TenantA_S8")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "TenantB_S8")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    # Case A: Same tenant, but different environment (Service in env1, Flow in env2) -> HTTP 400
    cross_env_payload = {
        "source_id": str(tenant_a["source_active"].id),
        "service_id": str(tenant_a["service"].id),
        "business_flow_id": str(tenant_a["flow2"].id),
        "event_type": "METRIC",
        "metric_name": "http_errors",
        "latency_ms": 50.0,
    }
    res_env = client.post("/api/v1/telemetry/ingest", json=cross_env_payload, headers=headers_a)
    assert res_env.status_code == 400
    assert "belongs to environment" in res_env.json()["detail"]

    # Case B: Cross-tenant business flow (Org A user submits Org B flow) -> HTTP 403
    cross_tenant_payload = {
        "source_id": str(tenant_a["source_active"].id),
        "service_id": str(tenant_a["service"].id),
        "business_flow_id": str(tenant_b["flow1"].id),
        "event_type": "METRIC",
        "metric_name": "http_errors",
        "latency_ms": 50.0,
    }
    res_tenant = client.post("/api/v1/telemetry/ingest", json=cross_tenant_payload, headers=headers_a)
    assert res_tenant.status_code == 403
    assert "does not belong to organization" in res_tenant.json()["detail"]


def test_telemetry_nonexistent_business_flow_rejected(client: TestClient, db_session: Session):
    """RG-TEN-002 Scenario 9: Business flow does not exist — rejected with HTTP 400."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "TenantA_S9")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}
    fake_flow_id = str(uuid.uuid4())

    payload = {
        "source_id": str(tenant_a["source_active"].id),
        "service_id": str(tenant_a["service"].id),
        "business_flow_id": fake_flow_id,
        "event_type": "METRIC",
        "metric_name": "http_errors",
        "latency_ms": 50.0,
    }
    res = client.post("/api/v1/telemetry/ingest", json=payload, headers=headers_a)
    assert res.status_code == 400
    assert "not found in database" in res.json()["detail"]


def test_telemetry_rejected_cross_tenant_guarantees_zero_persistence(client: TestClient, db_session: Session):
    """RG-TEN-002 Scenario 10: Rejected cross-tenant requests do not create telemetry events, jobs, or DLQ entries."""
    from app.models.telemetry import DeadLetterTelemetry, TelemetryEvent
    from app.models.telemetry_job import TelemetryJobRecord

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "TenantA_S10")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "TenantB_S10")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    # Initial baseline counts
    ev_a_before = db_session.query(TelemetryEvent).filter(TelemetryEvent.organization_id == tenant_a["org"].id).count()
    ev_b_before = db_session.query(TelemetryEvent).filter(TelemetryEvent.organization_id == tenant_b["org"].id).count()
    dlq_a_before = db_session.query(DeadLetterTelemetry).filter(DeadLetterTelemetry.organization_id == tenant_a["org"].id).count()
    dlq_b_before = db_session.query(DeadLetterTelemetry).filter(DeadLetterTelemetry.organization_id == tenant_b["org"].id).count()
    jobs_a_before = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.organization_id == tenant_a["org"].id).count()
    jobs_b_before = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.organization_id == tenant_b["org"].id).count()

    # 1. Foreign Service rejection (403)
    res_svc = client.post(
        "/api/v1/telemetry/ingest",
        json={
            "source_id": str(tenant_a["source_active"].id),
            "service_id": str(tenant_b["service"].id),
            "business_flow_id": str(tenant_a["flow1"].id),
            "event_type": "METRIC",
            "metric_name": "cross_test",
            "latency_ms": 100.0,
        },
        headers=headers_a,
    )
    assert res_svc.status_code == 403

    # 2. Foreign Source rejection (403)
    res_src = client.post(
        "/api/v1/telemetry/ingest",
        json={
            "source_id": str(tenant_b["source_active"].id),
            "service_id": str(tenant_a["service"].id),
            "business_flow_id": str(tenant_a["flow1"].id),
            "event_type": "METRIC",
            "metric_name": "cross_test",
            "latency_ms": 100.0,
        },
        headers=headers_a,
    )
    assert res_src.status_code == 403

    # 3. Foreign Business Flow rejection (403)
    res_flow = client.post(
        "/api/v1/telemetry/ingest",
        json={
            "source_id": str(tenant_a["source_active"].id),
            "service_id": str(tenant_a["service"].id),
            "business_flow_id": str(tenant_b["flow1"].id),
            "event_type": "METRIC",
            "metric_name": "cross_test",
            "latency_ms": 100.0,
        },
        headers=headers_a,
    )
    assert res_flow.status_code == 403

    # 4. Cross-environment Business Flow rejection (400)
    res_env = client.post(
        "/api/v1/telemetry/ingest",
        json={
            "source_id": str(tenant_a["source_active"].id),
            "service_id": str(tenant_a["service"].id),
            "business_flow_id": str(tenant_a["flow2"].id),
            "event_type": "METRIC",
            "metric_name": "cross_test",
            "latency_ms": 100.0,
        },
        headers=headers_a,
    )
    assert res_env.status_code == 400

    # 5. Nonexistent Business Flow rejection (400)
    res_nonexistent_flow = client.post(
        "/api/v1/telemetry/ingest",
        json={
            "source_id": str(tenant_a["source_active"].id),
            "service_id": str(tenant_a["service"].id),
            "business_flow_id": str(uuid.uuid4()),
            "event_type": "METRIC",
            "metric_name": "cross_test",
            "latency_ms": 100.0,
        },
        headers=headers_a,
    )
    assert res_nonexistent_flow.status_code == 400

    # Verify database counts strictly unchanged
    db_session.expire_all()
    assert db_session.query(TelemetryEvent).filter(TelemetryEvent.organization_id == tenant_a["org"].id).count() == ev_a_before
    assert db_session.query(TelemetryEvent).filter(TelemetryEvent.organization_id == tenant_b["org"].id).count() == ev_b_before
    assert db_session.query(DeadLetterTelemetry).filter(DeadLetterTelemetry.organization_id == tenant_a["org"].id).count() == dlq_a_before
    assert db_session.query(DeadLetterTelemetry).filter(DeadLetterTelemetry.organization_id == tenant_b["org"].id).count() == dlq_b_before
    assert db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.organization_id == tenant_a["org"].id).count() == jobs_a_before
    assert db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.organization_id == tenant_b["org"].id).count() == jobs_b_before


# --- RG-TEN-002 Stage 2B: Telemetry API Tenant Scoping & Source CRUD Authorization Tests ---


def add_user_membership(db: Session, user: User, org: Organization) -> OrganizationMember:
    """Helper to grant a user membership in an additional organization."""
    role = Role(name="Owner", code="owner", organization_id=org.id)
    db.add(role)
    db.commit()
    db.refresh(role)

    mem = OrganizationMember(user_id=user.id, organization_id=org.id, role_id=role.id)
    db.add(mem)
    db.commit()
    db.refresh(user)
    return mem


def test_stage2b_multi_org_reads_events_from_explicitly_selected_org(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 1: Multi-org user reads events from explicitly selected Org B; Org A excluded."""
    from app.models.telemetry import TelemetryEvent

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S1_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S1_B")

    # Add Org B membership to User A
    add_user_membership(db_session, tenant_a["user"], tenant_b["org"])
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    # Seed events into Org A and Org B
    ev_a = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="metric_a",
        latency_ms=10.0,
        timestamp=datetime.now(timezone.utc),
    )
    ev_b = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_b["org"].id,
        source_id=tenant_b["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="metric_b",
        latency_ms=20.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add_all([ev_a, ev_b])
    db_session.commit()

    # Query with organization_id=Org B
    res_b = client.get(f"/api/v1/telemetry/events?organization_id={tenant_b['org'].id}", headers=headers_a)
    assert res_b.status_code == 200
    events_b = res_b.json()
    returned_ids_b = [e["id"] for e in events_b]
    assert str(ev_b.id) in returned_ids_b
    assert str(ev_a.id) not in returned_ids_b

    # Query with organization_id=Org A
    res_a = client.get(f"/api/v1/telemetry/events?organization_id={tenant_a['org'].id}", headers=headers_a)
    assert res_a.status_code == 200
    events_a = res_a.json()
    returned_ids_a = [e["id"] for e in events_a]
    assert str(ev_a.id) in returned_ids_a
    assert str(ev_b.id) not in returned_ids_a


def test_stage2b_unauthorized_org_c_event_listing_returns_403(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 2: User belonging to A and B requests Org C events -> HTTP 403."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S2_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S2_B")
    tenant_c = setup_telemetry_tenant_fixture(client, db_session, "T2B_S2_C")

    # Add Org B to User A, but NOT Org C
    add_user_membership(db_session, tenant_a["user"], tenant_b["org"])
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    res = client.get(f"/api/v1/telemetry/events?organization_id={tenant_c['org'].id}", headers=headers_a)
    assert res.status_code == 403
    assert f"Not authorized for requested organization '{tenant_c['org'].id}'" in res.json()["detail"]


def test_stage2b_missing_org_fails_closed_for_multi_org_requests(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 3: Missing organization ID fails closed (HTTP 403) for multi-org user."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S3_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S3_B")

    add_user_membership(db_session, tenant_a["user"], tenant_b["org"])
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    expected_msg = "is required when user belongs to multiple organizations"

    # 1. GET /events
    res_ev = client.get("/api/v1/telemetry/events", headers=headers_a)
    assert res_ev.status_code == 403
    assert expected_msg in res_ev.json()["detail"]

    # 2. GET /dead-letter
    res_dlq = client.get("/api/v1/telemetry/dead-letter", headers=headers_a)
    assert res_dlq.status_code == 403
    assert expected_msg in res_dlq.json()["detail"]

    # 3. GET /stats
    res_stats = client.get("/api/v1/telemetry/stats", headers=headers_a)
    assert res_stats.status_code == 403
    assert expected_msg in res_stats.json()["detail"]

    # 4. GET /live-health
    res_health = client.get("/api/v1/telemetry/live-health", headers=headers_a)
    assert res_health.status_code == 403
    assert expected_msg in res_health.json()["detail"]

    # 5. GET /sources
    res_src = client.get("/api/v1/telemetry/sources", headers=headers_a)
    assert res_src.status_code == 403
    assert expected_msg in res_src.json()["detail"]


def test_stage2b_dead_letter_listing_is_organization_scoped(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 4: Dead-letter queue listing is organization-scoped."""
    from app.models.telemetry import DeadLetterTelemetry

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S4_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S4_B")

    add_user_membership(db_session, tenant_a["user"], tenant_b["org"])
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    dlq_a = DeadLetterTelemetry(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        raw_payload_json={"name": "payload_a"},
        rejection_reason="detail_a",
        validation_rule_code="RULE_A",
        created_at=datetime.now(timezone.utc),
    )
    dlq_b = DeadLetterTelemetry(
        id=uuid.uuid4(),
        organization_id=tenant_b["org"].id,
        source_id=tenant_b["source_active"].id,
        raw_payload_json={"name": "payload_b"},
        rejection_reason="detail_b",
        validation_rule_code="RULE_B",
        created_at=datetime.now(timezone.utc),
    )
    db_session.add_all([dlq_a, dlq_b])
    db_session.commit()

    # Query DLQ for Org A
    res_a = client.get(f"/api/v1/telemetry/dead-letter?organization_id={tenant_a['org'].id}", headers=headers_a)
    assert res_a.status_code == 200
    items_a = res_a.json()
    ids_a = [item["id"] for item in items_a]
    assert str(dlq_a.id) in ids_a
    assert str(dlq_b.id) not in ids_a

    # Query DLQ for Org B
    res_b = client.get(f"/api/v1/telemetry/dead-letter?organization_id={tenant_b['org'].id}", headers=headers_a)
    assert res_b.status_code == 200
    items_b = res_b.json()
    ids_b = [item["id"] for item in items_b]
    assert str(dlq_b.id) in ids_b
    assert str(dlq_a.id) not in ids_b


def test_stage2b_telemetry_statistics_are_organization_scoped(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 5: Telemetry stats and DLQ breakdown reflect only the selected organization."""
    from app.models.telemetry import DeadLetterTelemetry, TelemetryEvent

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S5_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S5_B")

    add_user_membership(db_session, tenant_a["user"], tenant_b["org"])
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    # Add 2 events and 1 DLQ for Org A
    ev_a1 = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="m1",
        latency_ms=10.0,
        timestamp=datetime.now(timezone.utc),
    )
    ev_a2 = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="m2",
        latency_ms=15.0,
        timestamp=datetime.now(timezone.utc),
    )
    dlq_a = DeadLetterTelemetry(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        raw_payload_json={},
        rejection_reason="detail",
        validation_rule_code="REJECT_A",
        created_at=datetime.now(timezone.utc),
    )
    # Add 1 event and 0 DLQ for Org B
    ev_b = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_b["org"].id,
        source_id=tenant_b["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="mb",
        latency_ms=25.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add_all([ev_a1, ev_a2, dlq_a, ev_b])
    db_session.commit()

    # Query Stats for Org A
    res_a = client.get(f"/api/v1/telemetry/stats?organization_id={tenant_a['org'].id}", headers=headers_a)
    assert res_a.status_code == 200
    data_a = res_a.json()
    assert data_a["validated_events"] == 2
    assert data_a["dead_letter_events"] == 1
    assert data_a["total_ingested"] == 3
    assert data_a["rejection_breakdown"].get("REJECT_A") == 1

    # Query Stats for Org B
    res_b = client.get(f"/api/v1/telemetry/stats?organization_id={tenant_b['org'].id}", headers=headers_a)
    assert res_b.status_code == 200
    data_b = res_b.json()
    assert data_b["validated_events"] == 1
    assert data_b["dead_letter_events"] == 0
    assert data_b["total_ingested"] == 1
    assert data_b["rejection_breakdown"] == {}


def test_stage2b_verification_endpoints_scoped_to_authorized_organization(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 6: Verification endpoints use authorized org and reject foreign services with 404."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S6_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S6_B")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    # 1. Flow Mapper Verify: Own service succeeds with authorized organization_id
    res_mapper_ok = client.post(
        f"/api/v1/telemetry/mapper/verify?organization_id={tenant_a['org'].id}",
        json={"service_id": str(tenant_a["service"].id), "event_type": "METRIC"},
        headers=headers_a,
    )
    assert res_mapper_ok.status_code == 200
    assert res_mapper_ok.json()["mapped_context"]["organization_id"] == str(tenant_a["org"].id)

    # 2. Flow Mapper Verify: Foreign service (Tenant B service with Tenant A auth) returns 404
    res_mapper_foreign = client.post(
        f"/api/v1/telemetry/mapper/verify?organization_id={tenant_a['org'].id}",
        json={"service_id": str(tenant_b["service"].id), "event_type": "METRIC"},
        headers=headers_a,
    )
    assert res_mapper_foreign.status_code == 404

    # 3. Health Verify: Foreign service returns 404
    res_health_foreign = client.post(
        f"/api/v1/telemetry/health/verify?organization_id={tenant_a['org'].id}",
        json={"service_id": str(tenant_b["service"].id)},
        headers=headers_a,
    )
    assert res_health_foreign.status_code == 404

    # 4. Impact Verify: Foreign service returns 404
    res_impact_foreign = client.post(
        f"/api/v1/telemetry/impact/verify?organization_id={tenant_a['org'].id}",
        json={"service_id": str(tenant_b["service"].id)},
        headers=headers_a,
    )
    assert res_impact_foreign.status_code == 404

    # 5. Risk Verify: Foreign service returns 404
    res_risk_foreign = client.post(
        f"/api/v1/telemetry/risk/verify?organization_id={tenant_a['org'].id}",
        json={"service_id": str(tenant_b["service"].id)},
        headers=headers_a,
    )
    assert res_risk_foreign.status_code == 404


def test_stage2b_source_creation_in_authorized_organization(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 7: Source creation in authorized org succeeds and associates properly."""
    from app.models.telemetry import TelemetrySource

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S7_A")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    payload = {
        "organization_id": str(tenant_a["org"].id),
        "name": "Prometheus Production Cluster",
        "source_type": "PROMETHEUS",
        "is_active": True,
        "config_json": {"scrape_interval": "15s"},
    }
    res = client.post("/api/v1/telemetry/sources", json=payload, headers=headers_a)
    assert res.status_code == 201
    data = res.json()
    assert data["name"] == "Prometheus Production Cluster"
    assert data["organization_id"] == str(tenant_a["org"].id)

    db_src = db_session.query(TelemetrySource).filter(TelemetrySource.id == uuid.UUID(data["id"])).first()
    assert db_src is not None
    assert db_src.organization_id == tenant_a["org"].id


def test_stage2b_source_creation_in_unauthorized_organization_returns_403(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 8: Source creation in unauthorized org returns 403 and creates no record."""
    from app.models.telemetry import TelemetrySource

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S8_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S8_B")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    src_count_before = db_session.query(TelemetrySource).filter(TelemetrySource.organization_id == tenant_b["org"].id).count()

    payload = {
        "organization_id": str(tenant_b["org"].id),
        "name": "Malicious Injected Source",
        "source_type": "OTLP",
        "is_active": True,
    }
    res = client.post("/api/v1/telemetry/sources", json=payload, headers=headers_a)
    assert res.status_code == 403
    assert f"User is not authorized to create telemetry sources for organization '{tenant_b['org'].id}'" in res.json()["detail"]

    src_count_after = db_session.query(TelemetrySource).filter(TelemetrySource.organization_id == tenant_b["org"].id).count()
    assert src_count_after == src_count_before


def test_stage2b_source_update_in_another_organization_returns_404(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 9: Source update in another org returns 404 and does not modify foreign source."""
    from app.models.telemetry import TelemetrySource

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S9_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S9_B")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    original_name = tenant_b["source_active"].name

    # Attempt to update Tenant B's source with Tenant A's token
    res = client.put(
        f"/api/v1/telemetry/sources/{tenant_b['source_active'].id}",
        json={"name": "Hacked Source Name"},
        headers=headers_a,
    )
    assert res.status_code == 404
    assert f"Telemetry source '{tenant_b['source_active'].id}' not found." in res.json()["detail"]

    # Verify Tenant B's source is unchanged
    db_session.expire_all()
    b_src = db_session.query(TelemetrySource).filter(TelemetrySource.id == tenant_b["source_active"].id).first()
    assert b_src.name == original_name


def test_stage2b_source_deletion_in_another_organization_returns_404(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 10: Source deletion in another org returns 404 and does not delete foreign source."""
    from app.models.telemetry import TelemetrySource

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S10_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S10_B")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    # Attempt to delete Tenant B's source with Tenant A's token
    res = client.delete(
        f"/api/v1/telemetry/sources/{tenant_b['source_active'].id}",
        headers=headers_a,
    )
    assert res.status_code == 404
    assert f"Telemetry source '{tenant_b['source_active'].id}' not found." in res.json()["detail"]

    # Verify Tenant B's source still exists in database
    db_session.expire_all()
    b_src = db_session.query(TelemetrySource).filter(TelemetrySource.id == tenant_b["source_active"].id).first()
    assert b_src is not None


def test_stage2b_source_listing_never_exposes_foreign_sources(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 11: Source listing never exposes foreign sources."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S11_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S11_B")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    res = client.get(f"/api/v1/telemetry/sources?organization_id={tenant_a['org'].id}", headers=headers_a)
    assert res.status_code == 200
    sources = res.json()
    source_ids = [s["id"] for s in sources]

    assert str(tenant_a["source_active"].id) in source_ids
    assert str(tenant_a["source_inactive"].id) in source_ids
    assert str(tenant_b["source_active"].id) not in source_ids
    assert str(tenant_b["source_inactive"].id) not in source_ids


def test_stage2b_superuser_access_and_scoping_policy(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2B Scenario 12: Superuser accesses any org with explicit param, fails closed with 403 when omitted."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2B_S12_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2B_S12_B")

    # Create Superuser
    admin_email = f"superuser_{uuid.uuid4().hex[:6]}@enterprise.io"
    client.post(
        "/api/v1/auth/register",
        json={"email": admin_email, "password": "SecurePassword123!", "full_name": "Root Admin"},
    )
    admin = db_session.query(User).filter(User.email == admin_email).first()
    admin.is_superuser = True
    db_session.commit()

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": admin_email, "password": "SecurePassword123!"},
    )
    admin_token = login_resp.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. Superuser accesses Org A events with explicit organization_id -> 200
    res_a = client.get(f"/api/v1/telemetry/events?organization_id={tenant_a['org'].id}", headers=admin_headers)
    assert res_a.status_code == 200

    # 2. Superuser accesses Org B events with explicit organization_id -> 200
    res_b = client.get(f"/api/v1/telemetry/events?organization_id={tenant_b['org'].id}", headers=admin_headers)
    assert res_b.status_code == 200

    # 3. Superuser omits organization_id when multiple organizations exist in DB -> 403
    res_missing = client.get("/api/v1/telemetry/events", headers=admin_headers)
    assert res_missing.status_code == 403
    assert "is required when user belongs to multiple organizations" in res_missing.json()["detail"]

    # 4. Superuser accesses Org A sources -> 200
    res_src_a = client.get(f"/api/v1/telemetry/sources?organization_id={tenant_a['org'].id}", headers=admin_headers)
    assert res_src_a.status_code == 200
    src_ids_a = [s["id"] for s in res_src_a.json()]
    assert str(tenant_a["source_active"].id) in src_ids_a


# --- RG-TEN-002 Stage 2C: Telemetry Event Detail IDOR Remediation Tests ---


def test_stage2c_event_detail_authorized_retrieval(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2C Scenario 1: User retrieves an event belonging to their selected organization."""
    from app.models.telemetry import TelemetryEvent

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2C_S1_A")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    ev_a = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="auth_service_latency",
        latency_ms=42.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(ev_a)
    db_session.commit()

    res = client.get(
        f"/api/v1/telemetry/events/{ev_a.id}?organization_id={tenant_a['org'].id}",
        headers=headers_a,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == str(ev_a.id)
    assert data["organization_id"] == str(tenant_a["org"].id)
    assert data["metric_name"] == "auth_service_latency"
    assert data["latency_ms"] == 42.0


def test_stage2c_event_detail_foreign_event_returns_404_without_payload(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2C Scenarios 2 & 3: Foreign event returns 404 and does not leak payload/IDs."""
    from app.models.telemetry import TelemetryEvent

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2C_S2_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2C_S2_B")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    ev_b = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_b["org"].id,
        source_id=tenant_b["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="top_secret_classified_metric",
        latency_ms=999.0,
        payload_json={"secret_token": "classified_org_b_payload_data"},
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(ev_b)
    db_session.commit()

    # User A attempts to access Tenant B's event with User A's organization_id
    res = client.get(
        f"/api/v1/telemetry/events/{ev_b.id}?organization_id={tenant_a['org'].id}",
        headers=headers_a,
    )
    assert res.status_code == 404
    data = res.json()
    assert data["detail"] == f"Telemetry event '{ev_b.id}' not found."

    # Assert no sensitive payload or metadata is leaked in response
    raw_response_text = res.text
    assert "top_secret_classified_metric" not in raw_response_text
    assert "classified_org_b_payload_data" not in raw_response_text
    assert str(tenant_b["source_active"].id) not in raw_response_text
    assert str(tenant_b["service"].id) not in raw_response_text
    assert str(tenant_b["org"].id) not in raw_response_text


def test_stage2c_event_detail_nonexistent_event_returns_404(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2C Scenario 4: Nonexistent event ID returns 404 with identical message."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2C_S4_A")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    fake_id = uuid.uuid4()
    res = client.get(
        f"/api/v1/telemetry/events/{fake_id}?organization_id={tenant_a['org'].id}",
        headers=headers_a,
    )
    assert res.status_code == 404
    assert res.json()["detail"] == f"Telemetry event '{fake_id}' not found."


def test_stage2c_event_detail_multi_org_missing_param_returns_403(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2C Scenario 5: Multi-organization user without organization_id receives 403."""
    from app.models.telemetry import TelemetryEvent

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2C_S5_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2C_S5_B")

    add_user_membership(db_session, tenant_a["user"], tenant_b["org"])
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    ev_a = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="multi_org_metric",
        latency_ms=55.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(ev_a)
    db_session.commit()

    # Query without organization_id query parameter
    res = client.get(f"/api/v1/telemetry/events/{ev_a.id}", headers=headers_a)
    assert res.status_code == 403
    assert "organization_id is required when user belongs to multiple organizations" in res.json()["detail"]


def test_stage2c_event_detail_multi_org_explicit_permitted_org(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2C Scenario 6: Multi-org user retrieves events from explicitly selected permitted orgs."""
    from app.models.telemetry import TelemetryEvent

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2C_S6_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2C_S6_B")

    add_user_membership(db_session, tenant_a["user"], tenant_b["org"])
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    ev_a = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="metric_org_a",
        latency_ms=10.0,
        timestamp=datetime.now(timezone.utc),
    )
    ev_b = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_b["org"].id,
        source_id=tenant_b["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="metric_org_b",
        latency_ms=20.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add_all([ev_a, ev_b])
    db_session.commit()

    # User retrieves ev_a with explicit Org A
    res_a = client.get(
        f"/api/v1/telemetry/events/{ev_a.id}?organization_id={tenant_a['org'].id}",
        headers=headers_a,
    )
    assert res_a.status_code == 200
    assert res_a.json()["id"] == str(ev_a.id)

    # User retrieves ev_b with explicit Org B
    res_b = client.get(
        f"/api/v1/telemetry/events/{ev_b.id}?organization_id={tenant_b['org'].id}",
        headers=headers_a,
    )
    assert res_b.status_code == 200
    assert res_b.json()["id"] == str(ev_b.id)

    # Cross-tenant attempt: ev_b with Org A -> 404
    res_cross = client.get(
        f"/api/v1/telemetry/events/{ev_b.id}?organization_id={tenant_a['org'].id}",
        headers=headers_a,
    )
    assert res_cross.status_code == 404


def test_stage2c_event_detail_unauthorized_org_param_returns_403(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2C Scenario 7: Unauthorized organization selector receives 403."""
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2C_S7_A")
    tenant_c = setup_telemetry_tenant_fixture(client, db_session, "T2C_S7_C")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    some_event_id = uuid.uuid4()
    res = client.get(
        f"/api/v1/telemetry/events/{some_event_id}?organization_id={tenant_c['org'].id}",
        headers=headers_a,
    )
    assert res.status_code == 403
    assert f"Not authorized for requested organization '{tenant_c['org'].id}'" in res.json()["detail"]


def test_stage2c_event_detail_single_org_user_omits_param_success(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2C Scenario 8: Single-organization user retains expected behavior when omitting param."""
    from app.models.telemetry import TelemetryEvent

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2C_S8_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2C_S8_B")
    headers_a = {"Authorization": f"Bearer {tenant_a['token']}"}

    ev_a = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="single_org_metric",
        latency_ms=18.0,
        timestamp=datetime.now(timezone.utc),
    )
    ev_b = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_b["org"].id,
        source_id=tenant_b["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="foreign_metric",
        latency_ms=99.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add_all([ev_a, ev_b])
    db_session.commit()

    # User A omits organization_id when accessing their own event -> succeeds (200)
    res_own = client.get(f"/api/v1/telemetry/events/{ev_a.id}", headers=headers_a)
    assert res_own.status_code == 200
    assert res_own.json()["id"] == str(ev_a.id)

    # User A omits organization_id when accessing foreign event -> fails closed with 404
    res_foreign = client.get(f"/api/v1/telemetry/events/{ev_b.id}", headers=headers_a)
    assert res_foreign.status_code == 404
    assert res_foreign.json()["detail"] == f"Telemetry event '{ev_b.id}' not found."


def test_stage2c_event_detail_superuser_access_and_scoping_policy(client: TestClient, db_session: Session):
    """RG-TEN-002 Stage 2C Scenario 9: Superuser follows Stage 2B scoping policy on event detail."""
    from app.models.telemetry import TelemetryEvent

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2C_S9_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2C_S9_B")

    ev_a = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="admin_viewable_a",
        latency_ms=12.0,
        timestamp=datetime.now(timezone.utc),
    )
    ev_b = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_b["org"].id,
        source_id=tenant_b["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="admin_viewable_b",
        latency_ms=24.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add_all([ev_a, ev_b])
    db_session.commit()

    # Create Superuser
    admin_email = f"superuser_c_{uuid.uuid4().hex[:6]}@enterprise.io"
    client.post(
        "/api/v1/auth/register",
        json={"email": admin_email, "password": "SecurePassword123!", "full_name": "Root Admin C"},
    )
    admin = db_session.query(User).filter(User.email == admin_email).first()
    admin.is_superuser = True
    db_session.commit()

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": admin_email, "password": "SecurePassword123!"},
    )
    admin_token = login_resp.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. Superuser accesses Org A event with explicit organization_id -> 200
    res_a = client.get(
        f"/api/v1/telemetry/events/{ev_a.id}?organization_id={tenant_a['org'].id}",
        headers=admin_headers,
    )
    assert res_a.status_code == 200
    assert res_a.json()["id"] == str(ev_a.id)

    # 2. Superuser accesses Org B event with explicit organization_id -> 200
    res_b = client.get(
        f"/api/v1/telemetry/events/{ev_b.id}?organization_id={tenant_b['org'].id}",
        headers=admin_headers,
    )
    assert res_b.status_code == 200
    assert res_b.json()["id"] == str(ev_b.id)

    # 3. Superuser omits organization_id when multiple organizations exist in DB -> 403
    res_missing = client.get(f"/api/v1/telemetry/events/{ev_a.id}", headers=admin_headers)
    assert res_missing.status_code == 403
    assert "organization_id is required when user belongs to multiple organizations" in res_missing.json()["detail"]

    # 4. Superuser provides Org A param for Org B event -> 404
    res_mismatch = client.get(
        f"/api/v1/telemetry/events/{ev_b.id}?organization_id={tenant_a['org'].id}",
        headers=admin_headers,
    )
    assert res_mismatch.status_code == 404
    assert res_mismatch.json()["detail"] == f"Telemetry event '{ev_b.id}' not found."


# ============================================================================
# RG-TEN-002 Stage 2D: Background Worker Tenant Ownership Validation Tests
# ============================================================================

@pytest.mark.anyio
async def test_stage2d_worker_valid_same_tenant_event_processes_successfully(client: TestClient, db_session: Session):
    """Test 1: Valid same-tenant queued event processes successfully through all stages."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.telemetry_job import TelemetryJobRecord
    from app.services.incident_generator import IncidentGeneratorService

    IncidentGeneratorService.clear_cache()
    tenant = setup_telemetry_tenant_fixture(client, db_session, "T2D_S1")
    org_id = tenant["org"].id

    event = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=tenant["source_active"].id,
        service_id=tenant["service"].id,
        business_flow_id=tenant["flow1"].id,
        event_type="METRIC",
        metric_name="latency_sla_breach",
        latency_ms=1600.0,
        status_code=500,
        error_count=10,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event)
    db_session.commit()

    success = await process_telemetry_closed_loop({}, str(event.id), str(org_id), db=db_session)
    assert success is True

    job = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event.id).first()
    assert job is not None
    assert job.status == "COMPLETED"
    assert job.incident_id is not None

    incident = db_session.query(IncidentRecord).filter(IncidentRecord.id == job.incident_id).first()
    assert incident is not None
    assert incident.organization_id == org_id
    assert incident.service_id == tenant["service"].id


@pytest.mark.anyio
async def test_stage2d_worker_job_organization_mismatch_fails_closed(client: TestClient, db_session: Session):
    """Test 2: Job organization differs from persisted event organization -> FAILED."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.telemetry_job import TelemetryJobRecord

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2D_S2_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2D_S2_B")

    event_a = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="mismatch_test",
        latency_ms=1500.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_a)
    db_session.commit()

    # Pre-create job with mismatched organization (Org B)
    job = TelemetryJobRecord(
        event_id=event_a.id,
        organization_id=tenant_b["org"].id,
        status="QUEUED",
        stage="HEALTH_CHECK",
    )
    db_session.add(job)
    db_session.commit()

    # Attempt processing under Org A (mismatch with job.organization_id)
    success = await process_telemetry_closed_loop({}, str(event_a.id), str(tenant_a["org"].id), db=db_session)
    assert success is False

    updated_job = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_a.id).first()
    assert updated_job.status == "FAILED"
    assert "TENANT_OWNERSHIP_MISMATCH" in updated_job.last_error
    assert "Job organization" in updated_job.last_error


@pytest.mark.anyio
async def test_stage2d_worker_event_id_not_found_in_supplied_organization_fails_closed(client: TestClient, db_session: Session):
    """Test 3: Event ID does not exist within the supplied organization -> FAILED."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.telemetry_job import TelemetryJobRecord

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2D_S3_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2D_S3_B")

    event_a = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="foreign_lookup_test",
        latency_ms=1200.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_a)
    db_session.commit()

    # Worker invoked with event_a.id but tenant_b's organization_id
    success = await process_telemetry_closed_loop({}, str(event_a.id), str(tenant_b["org"].id), db=db_session)
    assert success is False

    job = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_a.id).first()
    assert job is not None
    assert job.status == "FAILED"
    assert "TENANT_OWNERSHIP_MISMATCH" in job.last_error

    # Nonexistent event UUID entirely
    nonexistent_event_id = uuid.uuid4()
    success_none = await process_telemetry_closed_loop({}, str(nonexistent_event_id), str(tenant_a["org"].id), db=db_session)
    assert success_none is False
    job_none = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == nonexistent_event_id).first()
    assert job_none.status == "FAILED"
    assert "TENANT_OWNERSHIP_MISMATCH" in job_none.last_error


@pytest.mark.anyio
async def test_stage2d_worker_foreign_service_ownership_rejected(client: TestClient, db_session: Session):
    """Test 4: Event references a service belonging to another organization -> FAILED."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.telemetry_job import TelemetryJobRecord

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2D_S4_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2D_S4_B")

    # Org A event referencing Org B's service
    event_cross_svc = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="cross_svc_test",
        latency_ms=1800.0,
        status_code=500,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_cross_svc)
    db_session.commit()

    success = await process_telemetry_closed_loop({}, str(event_cross_svc.id), str(tenant_a["org"].id), db=db_session)
    assert success is False

    job = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_cross_svc.id).first()
    assert job.status == "FAILED"
    assert "TENANT_OWNERSHIP_MISMATCH" in job.last_error
    assert "Service" in job.last_error


@pytest.mark.anyio
async def test_stage2d_worker_foreign_source_ownership_rejected(client: TestClient, db_session: Session):
    """Test 5: Event references a source belonging to another organization -> FAILED."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.telemetry_job import TelemetryJobRecord

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2D_S5_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2D_S5_B")

    # Org A event referencing Org B's source
    event_cross_src = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_b["source_active"].id,
        service_id=tenant_a["service"].id,
        event_type="METRIC",
        metric_name="cross_src_test",
        latency_ms=1500.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_cross_src)
    db_session.commit()

    success = await process_telemetry_closed_loop({}, str(event_cross_src.id), str(tenant_a["org"].id), db=db_session)
    assert success is False

    job = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_cross_src.id).first()
    assert job.status == "FAILED"
    assert "TENANT_OWNERSHIP_MISMATCH" in job.last_error
    assert "TelemetrySource" in job.last_error


@pytest.mark.anyio
async def test_stage2d_worker_invalid_or_cross_organization_business_flow_rejected(client: TestClient, db_session: Session):
    """Test 6: Event references an invalid or cross-organization business flow -> FAILED."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.telemetry_job import TelemetryJobRecord

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2D_S6_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2D_S6_B")

    # Case A: Nonexistent business flow
    event_invalid_flow = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        business_flow_id=uuid.uuid4(),
        event_type="METRIC",
        metric_name="invalid_flow_test",
        latency_ms=1500.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_invalid_flow)
    db_session.commit()

    success_invalid = await process_telemetry_closed_loop({}, str(event_invalid_flow.id), str(tenant_a["org"].id), db=db_session)
    assert success_invalid is False
    job_invalid = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_invalid_flow.id).first()
    assert job_invalid.status == "FAILED"
    assert "TENANT_OWNERSHIP_MISMATCH" in job_invalid.last_error

    # Case B: Cross-organization business flow (Org B's flow)
    event_cross_flow = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        business_flow_id=tenant_b["flow1"].id,
        event_type="METRIC",
        metric_name="cross_flow_test",
        latency_ms=1500.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_cross_flow)
    db_session.commit()

    success_cross = await process_telemetry_closed_loop({}, str(event_cross_flow.id), str(tenant_a["org"].id), db=db_session)
    assert success_cross is False
    job_cross = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_cross_flow.id).first()
    assert job_cross.status == "FAILED"
    assert "TENANT_OWNERSHIP_MISMATCH" in job_cross.last_error
    assert "BusinessFlow" in job_cross.last_error


@pytest.mark.anyio
async def test_stage2d_worker_cross_environment_business_flow_rejected(client: TestClient, db_session: Session):
    """Test 7: Cross-environment business-flow association is rejected -> FAILED."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.telemetry_job import TelemetryJobRecord

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2D_S7")

    # service is in env1 (Prod), flow2 is in env2 (Staging)
    event_cross_env = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_a["service"].id,
        business_flow_id=tenant_a["flow2"].id,
        event_type="METRIC",
        metric_name="cross_env_flow_test",
        latency_ms=1500.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_cross_env)
    db_session.commit()

    success = await process_telemetry_closed_loop({}, str(event_cross_env.id), str(tenant_a["org"].id), db=db_session)
    assert success is False

    job = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_cross_env.id).first()
    assert job.status == "FAILED"
    assert "CROSS_ENVIRONMENT_BUSINESS_FLOW" in job.last_error


@pytest.mark.anyio
async def test_stage2d_worker_no_incident_created_when_ownership_validation_fails(client: TestClient, db_session: Session):
    """Test 8: No incident is created when ownership validation fails."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.incident import IncidentRecord
    from app.services.incident_generator import IncidentGeneratorService

    IncidentGeneratorService.clear_cache()
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2D_S8_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2D_S8_B")

    initial_incident_count = db_session.query(IncidentRecord).count()

    # Event with foreign service
    event_bad = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="no_inc_test",
        latency_ms=2500.0,
        status_code=500,
        error_count=50,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_bad)
    db_session.commit()

    success = await process_telemetry_closed_loop({}, str(event_bad.id), str(tenant_a["org"].id), db=db_session)
    assert success is False

    post_incident_count = db_session.query(IncidentRecord).count()
    assert post_incident_count == initial_incident_count


@pytest.mark.anyio
async def test_stage2d_worker_no_foreign_payload_or_identifiers_written_to_caller_dlq(client: TestClient, db_session: Session):
    """Test 9: No foreign payload or identifiers are written into caller's DLQ on worker rejection."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent, DeadLetterTelemetry

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2D_S9_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2D_S9_B")

    initial_dlq_a = db_session.query(DeadLetterTelemetry).filter(DeadLetterTelemetry.organization_id == tenant_a["org"].id).count()
    initial_dlq_total = db_session.query(DeadLetterTelemetry).count()

    event_b = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_b["org"].id,
        source_id=tenant_b["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="secret_metric_b",
        latency_ms=3000.0,
        payload_json={"sensitive_token": "secret-12345"},
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_b)
    db_session.commit()

    # Org A attempts to trigger worker on Org B event
    success = await process_telemetry_closed_loop({}, str(event_b.id), str(tenant_a["org"].id), db=db_session)
    assert success is False

    final_dlq_a = db_session.query(DeadLetterTelemetry).filter(DeadLetterTelemetry.organization_id == tenant_a["org"].id).count()
    final_dlq_total = db_session.query(DeadLetterTelemetry).count()

    # Zero writes to Org A's DLQ and zero new DLQ records overall
    assert final_dlq_a == initial_dlq_a
    assert final_dlq_total == initial_dlq_total


@pytest.mark.anyio
async def test_stage2d_worker_retry_processing_repeats_ownership_validation(client: TestClient, db_session: Session):
    """Test 10: Retry processing repeats ownership validation and fails closed again."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.telemetry_job import TelemetryJobRecord
    from app.models.incident import IncidentRecord

    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2D_S10_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2D_S10_B")

    event_bad = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="retry_validation_test",
        latency_ms=1800.0,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_bad)
    db_session.commit()

    # First execution -> Fails
    run1 = await process_telemetry_closed_loop({}, str(event_bad.id), str(tenant_a["org"].id), db=db_session)
    assert run1 is False

    job1 = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_bad.id).first()
    assert job1.status == "FAILED"
    assert "TENANT_OWNERSHIP_MISMATCH" in job1.last_error

    # Second execution (retry attempt) -> Ownership validation must repeat and fail again
    run2 = await process_telemetry_closed_loop({}, str(event_bad.id), str(tenant_a["org"].id), db=db_session)
    assert run2 is False

    job2 = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event_bad.id).first()
    assert job2.status == "FAILED"
    assert "TENANT_OWNERSHIP_MISMATCH" in job2.last_error

    # Ensure zero incidents created across both attempts
    incidents = db_session.query(IncidentRecord).filter(IncidentRecord.service_name.contains("T2D_S10")).all()
    assert len(incidents) == 0


@pytest.mark.anyio
async def test_stage2d_worker_legitimate_event_remains_processable_after_retry(client: TestClient, db_session: Session):
    """Test 11: A legitimate event remains processable after transient failure/retry."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.telemetry_job import TelemetryJobRecord
    from app.services.incident_generator import IncidentGeneratorService

    IncidentGeneratorService.clear_cache()
    tenant = setup_telemetry_tenant_fixture(client, db_session, "T2D_S11")
    org_id = tenant["org"].id

    event = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=tenant["source_active"].id,
        service_id=tenant["service"].id,
        business_flow_id=tenant["flow1"].id,
        event_type="METRIC",
        metric_name="transient_retry_test",
        latency_ms=1600.0,
        status_code=500,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event)
    db_session.commit()

    # Pre-populate job in RETRYING state with retry_count=1
    job = TelemetryJobRecord(
        event_id=event.id,
        organization_id=org_id,
        status="RETRYING",
        stage="HEALTH_CHECK",
        retry_count=1,
        max_retries=3,
        last_error="Transient connection timeout on previous attempt",
    )
    db_session.add(job)
    db_session.commit()

    # Run worker retry
    success = await process_telemetry_closed_loop({}, str(event.id), str(org_id), db=db_session)
    assert success is True

    updated_job = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == event.id).first()
    assert updated_job.status == "COMPLETED"
    assert updated_job.incident_id is not None


@pytest.mark.anyio
async def test_stage2d_worker_database_rollback_and_partial_write_behavior(client: TestClient, db_session: Session):
    """Test 12: Database rollback on validation failure leaves zero partially created incidents or records."""
    from app.workers.telemetry_worker import process_telemetry_closed_loop
    from app.models.telemetry import TelemetryEvent
    from app.models.incident import IncidentRecord
    from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
    from app.models.remediation import RemediationExecutionRecord
    from app.services.incident_generator import IncidentGeneratorService

    IncidentGeneratorService.clear_cache()
    tenant_a = setup_telemetry_tenant_fixture(client, db_session, "T2D_S12_A")
    tenant_b = setup_telemetry_tenant_fixture(client, db_session, "T2D_S12_B")

    # Mismatched event: Org A references Org B service with high latency
    event_mismatch = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=tenant_a["org"].id,
        source_id=tenant_a["source_active"].id,
        service_id=tenant_b["service"].id,
        event_type="METRIC",
        metric_name="rollback_behavior_test",
        latency_ms=2500.0,
        status_code=500,
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event_mismatch)
    db_session.commit()

    success = await process_telemetry_closed_loop({}, str(event_mismatch.id), str(tenant_a["org"].id), db=db_session)
    assert success is False

    # 1. No incident records created
    incidents = db_session.query(IncidentRecord).filter(IncidentRecord.service_id == tenant_b["service"].id).all()
    assert len(incidents) == 0

    # 2. No governance requests created
    govs = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.organization_id == tenant_a["org"].id).all()
    assert len(govs) == 0

    # 3. No remediation executions created
    rems = db_session.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.organization_id == tenant_a["org"].id).all()
    assert len(rems) == 0

    # 4. Safe audit log recorded with event_type TENANT_VALIDATION_FAILED
    audit = db_session.query(GovernanceAuditLog).filter(
        GovernanceAuditLog.organization_id == tenant_a["org"].id,
        GovernanceAuditLog.event_type == "TENANT_VALIDATION_FAILED",
    ).first()
    assert audit is not None
    assert audit.actor == "SYSTEM_WORKER"


# ============================================================================
# --- RG-SEC-002A: Environment & Business Flow Cross-Tenant IDOR Remediation Tests ---
# ============================================================================

def setup_idor_tenant_fixture(client: TestClient, db: Session, prefix: str) -> dict:
    """Helper to provision an isolated tenant with User, Org, Project, Environment, Service, and BusinessFlow."""
    email = f"idor_{prefix}_{uuid.uuid4().hex[:6]}@enterprise.io"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SecurePassword123!", "full_name": f"{prefix} User"},
    )
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    token = login_resp.json()["access_token"]
    user = db.query(User).filter(User.email == email).first()
    org = user.memberships[0].organization

    project = Project(organization_id=org.id, name=f"{prefix} Project")
    db.add(project)
    db.commit()
    db.refresh(project)

    env = Environment(project_id=project.id, name=f"{prefix} Prod Env", environment_type="PROD", region="us-east-1")
    db.add(env)
    db.commit()
    db.refresh(env)

    svc = Service(
        environment_id=env.id,
        name=f"{prefix} Service",
        service_type="MICROSERVICE",
        criticality="HIGH",
        health_status="HEALTHY",
    )
    db.add(svc)
    db.commit()
    db.refresh(svc)

    flow = BusinessFlow(
        environment_id=env.id,
        name=f"{prefix} Business Flow",
        sla_max_latency_ms=1000,
        version=1,
        status="ACTIVE",
        is_active=True,
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(flow)
    db.commit()
    db.refresh(flow)

    return {
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
        "user": user,
        "org": org,
        "project": project,
        "env": env,
        "service": svc,
        "flow": flow,
    }


def test_stage2a_idor_scenario_1_same_org_environment_read_succeeds(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 1: Same-organization environment read succeeds."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s1_a")

    res = client.get(f"/api/v1/environments/{tenant_a['env'].id}", headers=tenant_a["headers"])
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == str(tenant_a["env"].id)
    assert data["name"] == tenant_a["env"].name
    assert data["project_id"] == str(tenant_a["project"].id)


def test_stage2a_idor_scenario_2_foreign_org_environment_read_denied(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 2: Foreign-organization environment read is denied with 404 without leaking data."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s2_a")
    tenant_b = setup_idor_tenant_fixture(client, db_session, "s2_b")

    res = client.get(f"/api/v1/environments/{tenant_a['env'].id}", headers=tenant_b["headers"])
    assert res.status_code == 404
    assert res.json()["detail"] == "Environment not found."
    assert tenant_a["env"].name not in res.text
    assert str(tenant_a["project"].id) not in res.text


def test_stage2a_idor_scenario_3_foreign_org_environment_update_denied(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 3: Foreign-organization environment update is denied; DB record unchanged."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s3_a")
    tenant_b = setup_idor_tenant_fixture(client, db_session, "s3_b")
    original_name = tenant_a["env"].name

    res = client.put(
        f"/api/v1/environments/{tenant_a['env'].id}",
        json={"name": "HACKED_BY_TENANT_B", "region": "us-west-9"},
        headers=tenant_b["headers"],
    )
    assert res.status_code == 404
    assert res.json()["detail"] == "Environment not found."

    # Verify DB record remains completely unchanged
    db_session.expire_all()
    env_in_db = db_session.query(Environment).filter_by(id=tenant_a["env"].id).one()
    assert env_in_db.name == original_name
    assert env_in_db.region == "us-east-1"


def test_stage2a_idor_scenario_4_foreign_org_environment_deletion_denied(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 4: Foreign-organization environment deletion is denied; DB record remains."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s4_a")
    tenant_b = setup_idor_tenant_fixture(client, db_session, "s4_b")

    res = client.delete(f"/api/v1/environments/{tenant_a['env'].id}", headers=tenant_b["headers"])
    assert res.status_code == 404
    assert res.json()["detail"] == "Environment not found."

    # Verify DB record still exists
    db_session.expire_all()
    env_in_db = db_session.query(Environment).filter_by(id=tenant_a["env"].id).one_or_none()
    assert env_in_db is not None
    assert env_in_db.id == tenant_a["env"].id


def test_stage2a_idor_scenario_5_same_org_business_flow_read_succeeds(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 5: Same-organization business-flow read succeeds."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s5_a")

    res = client.get(f"/api/v1/business-flows/{tenant_a['flow'].id}", headers=tenant_a["headers"])
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == str(tenant_a["flow"].id)
    assert data["name"] == tenant_a["flow"].name
    assert data["environment_id"] == str(tenant_a["env"].id)


def test_stage2a_idor_scenario_6_foreign_org_business_flow_read_denied(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 6: Foreign-organization business-flow read is denied with 404 without data leak."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s6_a")
    tenant_b = setup_idor_tenant_fixture(client, db_session, "s6_b")

    res = client.get(f"/api/v1/business-flows/{tenant_a['flow'].id}", headers=tenant_b["headers"])
    assert res.status_code == 404
    assert res.json()["detail"] == "Business Flow not found."
    assert tenant_a["flow"].name not in res.text
    assert str(tenant_a["env"].id) not in res.text


def test_stage2a_idor_scenario_7_foreign_org_business_flow_update_denied(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 7: Foreign-organization business-flow update is denied; DB record unchanged."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s7_a")
    tenant_b = setup_idor_tenant_fixture(client, db_session, "s7_b")
    original_name = tenant_a["flow"].name
    original_status = tenant_a["flow"].status

    res = client.put(
        f"/api/v1/business-flows/{tenant_a['flow'].id}",
        json={"name": "HACKED_FLOW_NAME", "status": "COMPROMISED"},
        headers=tenant_b["headers"],
    )
    assert res.status_code == 404
    assert res.json()["detail"] == "Business Flow not found."

    # Verify DB record remains completely unchanged
    db_session.expire_all()
    flow_in_db = db_session.query(BusinessFlow).filter_by(id=tenant_a["flow"].id).one()
    assert flow_in_db.name == original_name
    assert flow_in_db.status == original_status


def test_stage2a_idor_scenario_8_foreign_org_business_flow_deletion_denied(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 8: Foreign-organization business-flow deletion is denied; DB record remains."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s8_a")
    tenant_b = setup_idor_tenant_fixture(client, db_session, "s8_b")

    res = client.delete(f"/api/v1/business-flows/{tenant_a['flow'].id}", headers=tenant_b["headers"])
    assert res.status_code == 404
    assert res.json()["detail"] == "Business Flow not found."

    # Verify DB record still exists
    db_session.expire_all()
    flow_in_db = db_session.query(BusinessFlow).filter_by(id=tenant_a["flow"].id).one_or_none()
    assert flow_in_db is not None
    assert flow_in_db.id == tenant_a["flow"].id


def test_stage2a_idor_scenario_9_cross_tenant_parent_child_associations_rejected(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 9: Cross-tenant parent-child associations are rejected."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s9_a")
    tenant_b = setup_idor_tenant_fixture(client, db_session, "s9_b")

    # 9a: User B tries to create environment under Tenant A's project
    res_env = client.post(
        "/api/v1/environments",
        json={"project_id": str(tenant_a["project"].id), "name": "Illegal Env"},
        headers=tenant_b["headers"],
    )
    assert res_env.status_code == 404
    assert res_env.json()["detail"] == "Project not found."

    # 9b: User B tries to create business flow under Tenant A's environment
    res_flow = client.post(
        "/api/v1/business-flows",
        json={"environment_id": str(tenant_a["env"].id), "name": "Illegal Flow"},
        headers=tenant_b["headers"],
    )
    assert res_flow.status_code == 404
    assert res_flow.json()["detail"] == "Environment not found."

    # 9c: User B tries to create service under Tenant A's environment
    res_svc = client.post(
        "/api/v1/services",
        json={"environment_id": str(tenant_a["env"].id), "name": "Illegal Service"},
        headers=tenant_b["headers"],
    )
    assert res_svc.status_code == 404
    assert res_svc.json()["detail"] == "Environment not found."

    # 9d: User A tries to link Tenant B's service into Tenant A's flow (cross-tenant connection)
    res_conn = client.post(
        "/api/v1/service-connections",
        json={
            "business_flow_id": str(tenant_a["flow"].id),
            "source_service_id": str(tenant_a["service"].id),
            "target_service_id": str(tenant_b["service"].id),
            "connection_type": "HTTP",
        },
        headers=tenant_a["headers"],
    )
    assert res_conn.status_code == 400
    assert "Services in connection must belong to the same environment and organization" in res_conn.json()["detail"]


def test_stage2a_idor_scenario_10_legitimate_same_tenant_operations_continue_working(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 10: Existing legitimate same-tenant operations continue working."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s10_a")

    # Create additional environment in Org A
    res_env = client.post(
        "/api/v1/environments",
        json={"project_id": str(tenant_a["project"].id), "name": "Staging Env", "environment_type": "STAGING"},
        headers=tenant_a["headers"],
    )
    assert res_env.status_code == 201
    env2_id = res_env.json()["id"]

    # List environments in project
    res_list_envs = client.get(f"/api/v1/environments?project_id={tenant_a['project'].id}", headers=tenant_a["headers"])
    assert res_list_envs.status_code == 200
    env_ids = [e["id"] for e in res_list_envs.json()]
    assert str(tenant_a["env"].id) in env_ids
    assert env2_id in env_ids

    # Create business flow in Org A
    res_flow = client.post(
        "/api/v1/business-flows",
        json={"environment_id": env2_id, "name": "Checkout Workflow"},
        headers=tenant_a["headers"],
    )
    assert res_flow.status_code == 201
    flow2_id = res_flow.json()["id"]

    # Update business flow in Org A
    res_update_flow = client.put(
        f"/api/v1/business-flows/{flow2_id}",
        json={"name": "Checkout Workflow V2", "sla_max_latency_ms": 750},
        headers=tenant_a["headers"],
    )
    assert res_update_flow.status_code == 200
    assert res_update_flow.json()["name"] == "Checkout Workflow V2"

    # Delete business flow in Org A
    res_del_flow = client.delete(f"/api/v1/business-flows/{flow2_id}", headers=tenant_a["headers"])
    assert res_del_flow.status_code == 204

    # Delete environment in Org A
    res_del_env = client.delete(f"/api/v1/environments/{env2_id}", headers=tenant_a["headers"])
    assert res_del_env.status_code == 204


def test_stage2a_idor_scenario_11_multi_org_explicit_selection_behaves_correctly(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 11: Multi-organization explicit selection behaves correctly."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s11_a")
    tenant_b = setup_idor_tenant_fixture(client, db_session, "s11_b")
    tenant_c = setup_idor_tenant_fixture(client, db_session, "s11_c")

    # Add User A as member of Tenant B as well
    role_b = Role(name="Member", code=f"member_{uuid.uuid4().hex[:4]}", organization_id=tenant_b["org"].id)
    db_session.add(role_b)
    db_session.commit()
    mem = OrganizationMember(user_id=tenant_a["user"].id, organization_id=tenant_b["org"].id, role_id=role_b.id)
    db_session.add(mem)
    db_session.commit()

    # User A accesses Tenant A env with explicit organization_id=org_a -> 200
    res_a = client.get(
        f"/api/v1/environments/{tenant_a['env'].id}?organization_id={tenant_a['org'].id}",
        headers=tenant_a["headers"],
    )
    assert res_a.status_code == 200
    assert res_a.json()["id"] == str(tenant_a["env"].id)

    # User A accesses Tenant B env with explicit organization_id=org_b -> 200
    res_b = client.get(
        f"/api/v1/environments/{tenant_b['env'].id}?organization_id={tenant_b['org'].id}",
        headers=tenant_a["headers"],
    )
    assert res_b.status_code == 200
    assert res_b.json()["id"] == str(tenant_b["env"].id)

    # User A accesses Tenant A env but selects organization_id=org_b (mismatch) -> 404
    res_mismatch = client.get(
        f"/api/v1/environments/{tenant_a['env'].id}?organization_id={tenant_b['org'].id}",
        headers=tenant_a["headers"],
    )
    assert res_mismatch.status_code == 404
    assert res_mismatch.json()["detail"] == "Environment not found."

    # User A passes unauthorized organization_id=org_c (not a member) -> 403
    res_unauth = client.get(
        f"/api/v1/environments/{tenant_a['env'].id}?organization_id={tenant_c['org'].id}",
        headers=tenant_a["headers"],
    )
    assert res_unauth.status_code == 403
    assert f"Not authorized for requested organization '{tenant_c['org'].id}'" in res_unauth.json()["detail"]

    # Same validation for Business Flows:
    # Explicit org_a on flow_a -> 200
    res_flow_a = client.get(
        f"/api/v1/business-flows/{tenant_a['flow'].id}?organization_id={tenant_a['org'].id}",
        headers=tenant_a["headers"],
    )
    assert res_flow_a.status_code == 200

    # Explicit org_b on flow_b -> 200
    res_flow_b = client.get(
        f"/api/v1/business-flows/{tenant_b['flow'].id}?organization_id={tenant_b['org'].id}",
        headers=tenant_a["headers"],
    )
    assert res_flow_b.status_code == 200

    # Explicit org_b on flow_a (mismatch) -> 404
    res_flow_mismatch = client.get(
        f"/api/v1/business-flows/{tenant_a['flow'].id}?organization_id={tenant_b['org'].id}",
        headers=tenant_a["headers"],
    )
    assert res_flow_mismatch.status_code == 404
    assert res_flow_mismatch.json()["detail"] == "Business Flow not found."

    # Explicit org_c (unauthorized) -> 403
    res_flow_unauth = client.get(
        f"/api/v1/business-flows/{tenant_a['flow'].id}?organization_id={tenant_c['org'].id}",
        headers=tenant_a["headers"],
    )
    assert res_flow_unauth.status_code == 403


def test_stage2a_idor_scenario_12_superuser_behavior_follows_established_policy(client: TestClient, db_session: Session):
    """RG-SEC-002A Scenario 12: Superuser behavior follows the existing established policy."""
    tenant_a = setup_idor_tenant_fixture(client, db_session, "s12_a")
    tenant_b = setup_idor_tenant_fixture(client, db_session, "s12_b")

    # Create Superuser
    admin_email = f"super_idor_{uuid.uuid4().hex[:6]}@enterprise.io"
    client.post(
        "/api/v1/auth/register",
        json={"email": admin_email, "password": "SecurePassword123!", "full_name": "Super Admin IDOR"},
    )
    admin = db_session.query(User).filter(User.email == admin_email).first()
    admin.is_superuser = True
    db_session.commit()

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": admin_email, "password": "SecurePassword123!"},
    )
    admin_headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    # 1. Superuser accesses Tenant A environment with explicit organization_id=org_a -> 200
    res_admin_a = client.get(
        f"/api/v1/environments/{tenant_a['env'].id}?organization_id={tenant_a['org'].id}",
        headers=admin_headers,
    )
    assert res_admin_a.status_code == 200
    assert res_admin_a.json()["id"] == str(tenant_a["env"].id)

    # 2. Superuser accesses Tenant B environment with explicit organization_id=org_b -> 200
    res_admin_b = client.get(
        f"/api/v1/environments/{tenant_b['env'].id}?organization_id={tenant_b['org'].id}",
        headers=admin_headers,
    )
    assert res_admin_b.status_code == 200
    assert res_admin_b.json()["id"] == str(tenant_b["env"].id)

    # 3. Superuser selects Tenant A organization scope for Tenant B environment (mismatch) -> 404
    res_admin_mismatch = client.get(
        f"/api/v1/environments/{tenant_b['env'].id}?organization_id={tenant_a['org'].id}",
        headers=admin_headers,
    )
    assert res_admin_mismatch.status_code == 404
    assert res_admin_mismatch.json()["detail"] == "Environment not found."

    # 4. Superuser accesses Business Flows with explicit scoping
    res_admin_flow_a = client.get(
        f"/api/v1/business-flows/{tenant_a['flow'].id}?organization_id={tenant_a['org'].id}",
        headers=admin_headers,
    )
    assert res_admin_flow_a.status_code == 200

    res_admin_flow_b = client.get(
        f"/api/v1/business-flows/{tenant_b['flow'].id}?organization_id={tenant_b['org'].id}",
        headers=admin_headers,
    )
    assert res_admin_flow_b.status_code == 200

    # 5. Superuser selects Tenant A scope for Tenant B flow (mismatch) -> 404
    res_admin_flow_mismatch = client.get(
        f"/api/v1/business-flows/{tenant_b['flow'].id}?organization_id={tenant_a['org'].id}",
        headers=admin_headers,
    )
    assert res_admin_flow_mismatch.status_code == 404
    assert res_admin_flow_mismatch.json()["detail"] == "Business Flow not found."

