"""Backend Integration & Unit Tests for Sprint F5.15 & RG-SEC-002F-02 Schema-Backed Demo Hardening."""

import uuid
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.project_management import BusinessFlow, Environment, Project, Service
from app.models.slo import SLODefinitionRecord
from app.models.telemetry import TelemetrySource


def get_auth_token_and_org(
    client: TestClient, db_session: Session, is_demo: bool = True
) -> tuple[str, str]:
    """Helper to register and login test user, returning (token, org_id).
    By default creates an explicitly classified demo organization for demo seeding tests.
    Pass is_demo=False to test ordinary enterprise organizations.
    """
    email = f"demo_tester_{uuid.uuid4().hex[:6]}@enterprise.io"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": "Demo Tester",
        },
    )
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    token = login_resp.json()["access_token"]

    user = db_session.query(User).filter(User.email == email).first()
    db_session.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).delete()
    db_session.commit()

    org = Organization(
        name=f"Org-{uuid.uuid4().hex[:4]}",
        slug=f"org-{uuid.uuid4().hex[:4]}",
        is_demo=is_demo,
    )
    db_session.add(org)
    db_session.commit()
    db_session.refresh(org)

    role = Role(name="Owner", code="owner", organization_id=org.id)
    db_session.add(role)
    db_session.commit()
    db_session.refresh(role)

    mem = OrganizationMember(user_id=user.id, organization_id=org.id, role_id=role.id)
    db_session.add(mem)
    db_session.commit()
    db_session.refresh(user)

    return token, str(org.id)


def test_1_new_isolated_demo_organizations_receive_is_demo_true(
    client: TestClient, db_session: Session
):
    """1. New isolated demo organizations created by zero-membership callers receive is_demo = true."""
    email = f"bare_demo_{uuid.uuid4().hex[:6]}@enterprise.io"
    password = "SecurePassword123!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Bare User"},
    )
    user = db_session.query(User).filter(User.email == email).first()
    db_session.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).delete()
    db_session.commit()

    login_resp = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    token = login_resp.json()["access_token"]

    res = client.post("/api/v1/demo/seed", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == status.HTTP_200_OK
    data = res.json()
    assert data["status"] == "SUCCESS"

    created_org_id = uuid.UUID(data["organization_id"])
    created_org = db_session.query(Organization).filter(Organization.id == created_org_id).first()
    assert created_org is not None
    assert created_org.is_demo is True
    assert created_org.name.startswith("Demo-Org-")


def test_2_existing_and_new_organizations_default_to_is_demo_false(
    client: TestClient, db_session: Session
):
    """2. Existing organizations and newly created ordinary organizations default to is_demo = false."""
    # Direct model instantiation default
    direct_org = Organization(
        name=f"Standard-Corp-{uuid.uuid4().hex[:4]}",
        slug=f"standard-corp-{uuid.uuid4().hex[:4]}",
    )
    db_session.add(direct_org)
    db_session.commit()
    db_session.refresh(direct_org)
    assert direct_org.is_demo is False

    # Creation through register API
    email = f"standard_{uuid.uuid4().hex[:6]}@enterprise.io"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": "Standard User",
        },
    )
    user = db_session.query(User).filter(User.email == email).first()
    assert len(user.organization_memberships) > 0
    user_org = user.organization_memberships[0].organization
    assert user_org.is_demo is False


def test_3_existing_empty_organization_rejected(client: TestClient, db_session: Session):
    """3. An existing empty organization (is_demo=False) is rejected with HTTP 403."""
    token, org_id = get_auth_token_and_org(client, db_session, is_demo=False)
    headers = {"Authorization": f"Bearer {token}"}
    org_uuid = uuid.UUID(org_id)

    count_proj_before = db_session.query(Project).filter(Project.organization_id == org_uuid).count()
    count_svc_before = db_session.query(Service).count()

    res = client.post(f"/api/v1/demo/seed?organization_id={org_id}", headers=headers)
    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert "Cannot seed demo data into an ordinary organization" in res.json()["detail"]

    # Negative side-effect assertions: zero demo records added
    assert db_session.query(Project).filter(Project.organization_id == org_uuid).count() == count_proj_before
    assert db_session.query(Service).count() == count_svc_before


def test_4_existing_organization_with_only_rootguard_enterprise_project_rejected(
    client: TestClient, db_session: Session
):
    """4. An ordinary organization containing only a project named 'rootguard-enterprise' is rejected."""
    token, org_id = get_auth_token_and_org(client, db_session, is_demo=False)
    headers = {"Authorization": f"Bearer {token}"}
    org_uuid = uuid.UUID(org_id)

    # Legitimate internal project happens to be named rootguard-enterprise
    real_proj = Project(
        organization_id=org_uuid,
        name="rootguard-enterprise",
        description="Legitimate Internal Architecture Project",
    )
    db_session.add(real_proj)
    db_session.commit()

    count_svc_before = db_session.query(Service).count()

    res = client.post(f"/api/v1/demo/seed?organization_id={org_id}", headers=headers)
    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert "Cannot seed demo data into an ordinary organization" in res.json()["detail"]

    # Negative side-effect: no demo services attached
    assert db_session.query(Service).count() == count_svc_before


def test_5_organization_with_rootguard_enterprise_and_non_demo_entities_rejected(
    client: TestClient, db_session: Session
):
    """5. An organization with 'rootguard-enterprise' and existing non-demo entities is rejected."""
    token, org_id = get_auth_token_and_org(client, db_session, is_demo=False)
    headers = {"Authorization": f"Bearer {token}"}
    org_uuid = uuid.UUID(org_id)

    real_proj = Project(organization_id=org_uuid, name="rootguard-enterprise")
    db_session.add(real_proj)
    db_session.commit()
    db_session.refresh(real_proj)

    real_env = Environment(project_id=real_proj.id, name="staging", environment_type="STAGING")
    db_session.add(real_env)
    db_session.commit()
    db_session.refresh(real_env)

    real_svc = Service(
        environment_id=real_env.id,
        name="custom-billing-worker",
        service_type="MICROSERVICE",
        health_status="HEALTHY",
    )
    real_src = TelemetrySource(
        organization_id=org_uuid,
        name="corporate-datadog-stream",
        source_type="OTLP",
    )
    db_session.add_all([real_svc, real_src])
    db_session.commit()

    count_svc_before = db_session.query(Service).count()

    res = client.post(f"/api/v1/demo/seed?organization_id={org_id}", headers=headers)
    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert "Cannot seed demo data into an ordinary organization" in res.json()["detail"]

    # Negative side-effect: demo service "payment-gateway" was NOT created
    assert db_session.query(Service).count() == count_svc_before
    assert (
        db_session.query(Service)
        .filter(Service.name == "payment-gateway", Service.environment_id == real_env.id)
        .count()
        == 0
    )


def test_6_explicitly_classified_demo_organization_can_be_seeded(
    client: TestClient, db_session: Session
):
    """6. An explicitly classified demo organization (is_demo=True) can be successfully seeded."""
    token, org_id = get_auth_token_and_org(client, db_session, is_demo=True)
    headers = {"Authorization": f"Bearer {token}"}
    org_uuid = uuid.UUID(org_id)

    res = client.post(f"/api/v1/demo/seed?organization_id={org_id}", headers=headers)
    assert res.status_code == status.HTTP_200_OK
    data = res.json()
    assert data["status"] == "SUCCESS"
    assert data["organization_id"] == org_id
    assert data["service_name"] == "payment-gateway"

    # Database state assertions
    assert db_session.query(Project).filter(Project.organization_id == org_uuid).count() == 1
    assert db_session.query(TelemetrySource).filter(TelemetrySource.organization_id == org_uuid).count() == 1
    assert db_session.query(SLODefinitionRecord).filter(SLODefinitionRecord.organization_id == org_uuid).count() == 1


def test_7_demo_seed_endpoint_idempotency(client: TestClient, db_session: Session):
    """7. Verifies /api/v1/demo/seed is strictly idempotent on repeated calls."""
    token, org_id = get_auth_token_and_org(client, db_session, is_demo=True)
    headers = {"Authorization": f"Bearer {token}", "X-Demo-Mode": "true"}
    org_uuid = uuid.UUID(org_id)

    # First Seed Call
    res1 = client.post("/api/v1/demo/seed", headers=headers)
    assert res1.status_code == status.HTTP_200_OK
    data1 = res1.json()

    count_proj_after_first = db_session.query(Project).filter(Project.organization_id == org_uuid).count()
    count_svc_after_first = db_session.query(Service).count()

    # Second Seed Call (Must be Idempotent)
    res2 = client.post("/api/v1/demo/seed", headers=headers)
    assert res2.status_code == status.HTTP_200_OK
    data2 = res2.json()

    assert data2["service_id"] == data1["service_id"]
    assert data2["environment_id"] == data1["environment_id"]
    assert data2["project_id"] == data1["project_id"]
    assert data2["source_id"] == data1["source_id"]

    assert db_session.query(Project).filter(Project.organization_id == org_uuid).count() == count_proj_after_first
    assert db_session.query(Service).count() == count_svc_after_first


def test_8_non_production_multi_org_user_without_target_fails_closed(
    client: TestClient, db_session: Session
):
    """8. Non-production multi-org user without explicit target fails closed with HTTP 403."""
    email_multi = f"multi_demo_{uuid.uuid4().hex[:6]}@enterprise.io"
    password = "Password123!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email_multi, "password": password, "full_name": "Multi User"},
    )
    user_multi = db_session.query(User).filter(User.email == email_multi).first()
    db_session.query(OrganizationMember).filter(OrganizationMember.user_id == user_multi.id).delete()
    db_session.commit()

    org_1 = Organization(
        name=f"Demo-1-{uuid.uuid4().hex[:4]}",
        slug=f"demo-1-{uuid.uuid4().hex[:4]}",
        is_demo=True,
    )
    org_2 = Organization(
        name=f"Demo-2-{uuid.uuid4().hex[:4]}",
        slug=f"demo-2-{uuid.uuid4().hex[:4]}",
        is_demo=True,
    )
    db_session.add_all([org_1, org_2])
    db_session.commit()
    db_session.refresh(org_1)
    db_session.refresh(org_2)

    role_1 = Role(name="Owner 1", code="owner", organization_id=org_1.id)
    role_2 = Role(name="Owner 2", code="owner", organization_id=org_2.id)
    db_session.add_all([role_1, role_2])
    db_session.commit()

    mem_1 = OrganizationMember(user_id=user_multi.id, organization_id=org_1.id, role_id=role_1.id)
    mem_2 = OrganizationMember(user_id=user_multi.id, organization_id=org_2.id, role_id=role_2.id)
    db_session.add_all([mem_1, mem_2])
    db_session.commit()

    login_resp = client.post(
        "/api/v1/auth/login", json={"email": email_multi, "password": password}
    )
    token_multi = login_resp.json()["access_token"]
    headers_multi = {"Authorization": f"Bearer {token_multi}"}

    count_proj_before = db_session.query(Project).count()

    res = client.post("/api/v1/demo/seed", headers=headers_multi)
    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert "organization_id is required when user belongs to multiple organizations." in res.json()["detail"]
    assert db_session.query(Project).count() == count_proj_before


def test_9_foreign_organizations_remain_inaccessible(client: TestClient, db_session: Session):
    """9. Explicitly targeting a foreign demo organization is rejected with HTTP 403."""
    token_a, org_a = get_auth_token_and_org(client, db_session, is_demo=True)
    _, org_b = get_auth_token_and_org(client, db_session, is_demo=True)

    headers_a = {"Authorization": f"Bearer {token_a}"}

    count_proj_before = db_session.query(Project).filter(Project.organization_id == uuid.UUID(org_b)).count()

    res = client.post(f"/api/v1/demo/seed?organization_id={org_b}", headers=headers_a)
    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert db_session.query(Project).filter(Project.organization_id == uuid.UUID(org_b)).count() == count_proj_before


def test_10_zero_membership_callers_cannot_target_existing_organizations(
    client: TestClient, db_session: Session
):
    """10. Zero-membership callers cannot target existing organizations (demo or ordinary)."""
    # Existing demo and ordinary organizations
    demo_org = Organization(
        name=f"Existing-Demo-{uuid.uuid4().hex[:4]}",
        slug=f"existing-demo-{uuid.uuid4().hex[:4]}",
        is_demo=True,
    )
    ord_org = Organization(
        name=f"Existing-Ordinary-{uuid.uuid4().hex[:4]}",
        slug=f"existing-ordinary-{uuid.uuid4().hex[:4]}",
        is_demo=False,
    )
    db_session.add_all([demo_org, ord_org])
    db_session.commit()

    email_bare = f"zero_mem_{uuid.uuid4().hex[:6]}@enterprise.io"
    password = "SecurePassword123!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email_bare, "password": password, "full_name": "Zero Mem"},
    )
    user_bare = db_session.query(User).filter(User.email == email_bare).first()
    db_session.query(OrganizationMember).filter(OrganizationMember.user_id == user_bare.id).delete()
    db_session.commit()

    login_resp = client.post(
        "/api/v1/auth/login", json={"email": email_bare, "password": password}
    )
    token_bare = login_resp.json()["access_token"]
    headers_bare = {"Authorization": f"Bearer {token_bare}"}

    # Cannot target existing demo org
    res1 = client.post(f"/api/v1/demo/seed?organization_id={demo_org.id}", headers=headers_bare)
    assert res1.status_code == status.HTTP_403_FORBIDDEN

    # Cannot target existing ordinary org
    res2 = client.post(f"/api/v1/demo/seed?organization_id={ord_org.id}", headers=headers_bare)
    assert res2.status_code == status.HTTP_403_FORBIDDEN


def test_11_production_remains_blocked_regardless_of_debug_header_or_superuser(
    client: TestClient, db_session: Session, monkeypatch
):
    """11. Production remains blocked regardless of DEBUG, X-Demo-Mode, or superuser status."""
    token, _ = get_auth_token_and_org(client, db_session, is_demo=True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    # Regular user with X-Demo-Mode
    res1 = client.post(
        "/api/v1/demo/seed",
        headers={"Authorization": f"Bearer {token}", "X-Demo-Mode": "true"},
    )
    assert res1.status_code == status.HTTP_403_FORBIDDEN
    assert "Demo seeding is strictly disabled in production environments." in res1.json()["detail"]

    # Regular user with DEBUG=True
    monkeypatch.setattr(type(settings), "DEBUG", True, raising=False)
    res2 = client.post(
        "/api/v1/demo/seed",
        headers={"Authorization": f"Bearer {token}", "X-Demo-Mode": "true"},
    )
    assert res2.status_code == status.HTTP_403_FORBIDDEN

    # Superuser in production
    email_super = f"super_p_{uuid.uuid4().hex[:6]}@enterprise.io"
    password = "SuperPassword123!"
    client.post(
        "/api/v1/auth/register",
        json={"email": email_super, "password": password, "full_name": "Super Admin"},
    )
    user_super = db_session.query(User).filter(User.email == email_super).first()
    user_super.is_superuser = True
    db_session.commit()

    login_resp = client.post(
        "/api/v1/auth/login", json={"email": email_super, "password": password}
    )
    super_token = login_resp.json()["access_token"]

    res3 = client.post(
        "/api/v1/demo/seed",
        headers={"Authorization": f"Bearer {super_token}", "X-Demo-Mode": "true"},
    )
    assert res3.status_code == status.HTTP_403_FORBIDDEN


def test_12_rejected_requests_produce_no_partial_demo_records(
    client: TestClient, db_session: Session
):
    """12. Rejected requests produce zero partial demo records."""
    token, org_id = get_auth_token_and_org(client, db_session, is_demo=False)
    headers = {"Authorization": f"Bearer {token}"}

    count_proj_before = db_session.query(Project).count()
    count_env_before = db_session.query(Environment).count()
    count_svc_before = db_session.query(Service).count()
    count_flow_before = db_session.query(BusinessFlow).count()
    count_src_before = db_session.query(TelemetrySource).count()
    count_slo_before = db_session.query(SLODefinitionRecord).count()

    res = client.post(f"/api/v1/demo/seed?organization_id={org_id}", headers=headers)
    assert res.status_code == status.HTTP_403_FORBIDDEN

    assert db_session.query(Project).count() == count_proj_before
    assert db_session.query(Environment).count() == count_env_before
    assert db_session.query(Service).count() == count_svc_before
    assert db_session.query(BusinessFlow).count() == count_flow_before
    assert db_session.query(TelemetrySource).count() == count_src_before
    assert db_session.query(SLODefinitionRecord).count() == count_slo_before


def test_13_ordinary_organizations_cannot_become_demo_tenants_through_api(
    client: TestClient, db_session: Session
):
    """13. Ordinary organizations cannot become demo tenants through public API endpoints."""
    token, org_id = get_auth_token_and_org(client, db_session, is_demo=False)
    headers = {"Authorization": f"Bearer {token}"}

    # Attempt to create org with is_demo=true
    create_resp = client.post(
        "/api/v1/organizations",
        json={"name": "Hacker Demo Org", "is_demo": True},
        headers=headers,
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    created_id = uuid.UUID(create_resp.json()["id"])
    created_org = db_session.query(Organization).filter(Organization.id == created_id).first()
    assert created_org.is_demo is False

    # Attempt to update org with is_demo=true
    update_resp = client.put(
        f"/api/v1/organizations/{created_id}",
        json={"name": "Hacker Demo Org Updated", "is_demo": True},
        headers=headers,
    )
    assert update_resp.status_code == status.HTTP_200_OK
    db_session.refresh(created_org)
    assert created_org.is_demo is False


def test_demo_seed_tenant_isolation(client: TestClient, db_session: Session):
    """Verifies User A seeding does not pollute or override User B's tenant entities."""
    token_a, org_a = get_auth_token_and_org(client, db_session, is_demo=True)
    token_b, org_b = get_auth_token_and_org(client, db_session, is_demo=True)

    res_a = client.post(
        "/api/v1/demo/seed",
        headers={"Authorization": f"Bearer {token_a}", "X-Demo-Mode": "true"},
    )
    res_b = client.post(
        "/api/v1/demo/seed",
        headers={"Authorization": f"Bearer {token_b}", "X-Demo-Mode": "true"},
    )

    assert res_a.status_code == status.HTTP_200_OK
    assert res_b.status_code == status.HTTP_200_OK

    data_a = res_a.json()
    data_b = res_b.json()

    assert data_a["organization_id"] == org_a
    assert data_b["organization_id"] == org_b
    assert data_a["organization_id"] != data_b["organization_id"]
    assert data_a["project_id"] != data_b["project_id"]
    assert data_a["source_id"] != data_b["source_id"]


def test_trigger_outage_telemetry_flow(client: TestClient, db_session: Session):
    """Verifies seeding followed by failure telemetry ingestion triggers closed-loop pipeline."""
    token, org_id = get_auth_token_and_org(client, db_session, is_demo=True)
    headers = {"Authorization": f"Bearer {token}", "X-Demo-Mode": "true"}

    seed_res = client.post("/api/v1/demo/seed", headers=headers)
    assert seed_res.status_code == status.HTTP_200_OK
    seed_data = seed_res.json()

    telemetry_payload = {
        "source_id": seed_data["source_id"],
        "service_id": seed_data["service_id"],
        "business_flow_id": seed_data["business_flow_id"],
        "event_type": "METRIC",
        "metric_name": "latency",
        "latency_ms": 2580.0,
        "error_count": 24,
        "status_code": 500,
    }

    ingest_res = client.post("/api/v1/telemetry/ingest", json=telemetry_payload, headers=headers)
    assert ingest_res.status_code in [
        status.HTTP_200_OK,
        status.HTTP_201_CREATED,
        status.HTTP_202_ACCEPTED,
    ]
    ingest_data = ingest_res.json()
    assert ingest_data["status"] in ["SUCCESS", "ACCEPTED"]
    assert ingest_data["event_id"] is not None
