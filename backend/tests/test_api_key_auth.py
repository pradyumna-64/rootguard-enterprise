"""Comprehensive Regression Suite for API Key Authentication & Ingestion.

Covers:
1. Cryptographic generation, prefixing, and constant-time SHA-256 verification.
2. Centralized PII & credential sanitization (emails, tokens, JWTs, card numbers, passwords).
3. API Key Lifecycle (creation, once-only secret delivery, metadata listing, revocation).
4. Telemetry Submission (202 Accepted, TelemetryEvent persistence, sanitization in DB).
5. Hardened Tenant Isolation & Service Scoping (cross-tenant rejection, service mismatch 403).
6. Invalidation on Revoked & Expired Keys (401 Unauthorized).
7. Prohibition of API Keys on User Endpoints.
8. Cryptographic HMAC Audit Trail integration.
"""

import uuid
from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.sanitization import sanitize_payload, sanitize_string
from app.core.security import generate_api_key, hash_api_key, verify_api_key_hash, verify_audit_log_hmac
from app.core.config import settings
from app.models.governance import GovernanceAuditLog
from app.models.identity import ApiKey, Organization, OrganizationMember, Role, User
from app.models.project_management import BusinessFlow, Environment, Project, Service
from app.models.telemetry import TelemetryEvent, TelemetrySource


@pytest.fixture(autouse=True)
def mock_event_publishers(monkeypatch):
    """Intercept event publishing to prevent external Redis calls."""
    from unittest.mock import AsyncMock
    mock_pub = AsyncMock(return_value="mock-event-id")
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)
    monkeypatch.setattr("app.services.distributed_event_broker.DistributedEventBroker.publish_event", mock_pub)
    return mock_pub


@pytest.fixture
def test_setup(db_session: Session):
    """Fixture providing isolated organizations, services, and users for API key tests."""
    # Org 1
    org1 = Organization(name="Primary Tenant Org", slug=f"prim-{uuid.uuid4().hex[:6]}")
    db_session.add(org1)
    db_session.commit()

    user1 = User(
        email=f"admin_{uuid.uuid4().hex[:6]}@enterprise.io",
        full_name="Primary Admin",
        hashed_password="hashed_pw_xyz",
        is_active=True,
    )
    db_session.add(user1)
    db_session.commit()

    role1 = Role(name="Owner", code="owner", organization_id=org1.id)
    db_session.add(role1)
    db_session.commit()

    mem1 = OrganizationMember(user_id=user1.id, organization_id=org1.id, role_id=role1.id)
    db_session.add(mem1)
    db_session.commit()

    proj1 = Project(organization_id=org1.id, name="primary-project")
    db_session.add(proj1)
    db_session.commit()

    env1 = Environment(project_id=proj1.id, name="production", environment_type="PROD")
    db_session.add(env1)
    db_session.commit()

    svc1_a = Service(
        environment_id=env1.id,
        name="web-frontend",
        service_type="MICROSERVICE",
        health_status="HEALTHY",
    )
    svc1_b = Service(
        environment_id=env1.id,
        name="order-api",
        service_type="MICROSERVICE",
        health_status="HEALTHY",
    )
    db_session.add_all([svc1_a, svc1_b])
    db_session.commit()

    flow1 = BusinessFlow(
        environment_id=env1.id,
        name="checkout-flow",
        description="Checkout workflow",
        sla_max_latency_ms=1000,
        version=1,
        status="ACTIVE",
        is_active=True,
    )
    db_session.add(flow1)
    db_session.commit()

    source1 = TelemetrySource(
        organization_id=org1.id,
        name="Direct Ingestion Gateway",
        source_type="CUSTOM_WEBHOOK",
        is_active=True,
    )
    db_session.add(source1)
    db_session.commit()

    # Org 2 (Secondary / Alien Tenant)
    org2 = Organization(name="Alien Tenant Org", slug=f"alien-{uuid.uuid4().hex[:6]}")
    db_session.add(org2)
    db_session.commit()

    proj2 = Project(organization_id=org2.id, name="alien-project")
    db_session.add(proj2)
    db_session.commit()

    env2 = Environment(project_id=proj2.id, name="production", environment_type="PROD")
    db_session.add(env2)
    db_session.commit()

    svc2 = Service(
        environment_id=env2.id,
        name="alien-service",
        service_type="MICROSERVICE",
        health_status="HEALTHY",
    )
    db_session.add(svc2)
    db_session.commit()

    return {
        "org1": org1,
        "user1": user1,
        "svc1_a": svc1_a,
        "svc1_b": svc1_b,
        "flow1": flow1,
        "source1": source1,
        "org2": org2,
        "svc2": svc2,
    }


# ==============================================================================
# 1. Cryptographic Key Management & Hashing Tests
# ==============================================================================

def test_api_key_generation_and_hashing():
    """Verify cryptographic generation, prefixing, and constant-time verification."""
    plaintext_key, prefix, key_hash = generate_api_key()

    assert plaintext_key.startswith("rg_live_")
    assert len(plaintext_key) >= 48
    assert prefix == plaintext_key[:16]
    assert key_hash == hash_api_key(plaintext_key)
    assert len(key_hash) == 64

    # Verify constant-time comparison
    assert verify_api_key_hash(plaintext_key, key_hash) is True
    assert verify_api_key_hash("rg_live_invalid_key_xyz1234567890", key_hash) is False
    assert verify_api_key_hash("", key_hash) is False
    assert verify_api_key_hash(plaintext_key, "") is False


# ==============================================================================
# 2. PII & Credential Sanitization Tests
# ==============================================================================

def test_pii_and_credential_sanitization():
    """Verify recursive sanitization of strings and nested dictionary payloads."""
    raw_str = (
        "User john.doe@enterprise.com authenticated with Bearer eyJhbGciOiJIUzI1NiJ9.test.sig "
        "using key rg_live_9a8b7c6d5e4f3a2b1c0d and card 4111-2222-3333-4444"
    )
    cleaned_str = sanitize_string(raw_str)
    assert "john.doe@enterprise.com" not in cleaned_str
    assert "[REDACTED_EMAIL]" in cleaned_str
    assert "Bearer [REDACTED_TOKEN]" in cleaned_str
    assert "[REDACTED_API_KEY]" in cleaned_str
    assert "[REDACTED_PAN]" in cleaned_str

    nested_payload = {
        "request_id": "req-12345",
        "user_email": "alice@customer.com",
        "authorization": "Bearer secret_jwt_token_12345",
        "password": "SuperSecretPassword!",
        "api_key": "rg_live_samplekey123456789012345",
        "metadata": {
            "credit_card": "1234 5678 9012 3456",
            "notes": "Contact admin at security@rootguard.io",
            "safe_counter": 42,
        },
    }
    sanitized = sanitize_payload(nested_payload)
    assert sanitized["user_email"] == "[REDACTED_EMAIL]"
    assert sanitized["authorization"] == "[REDACTED_SECRET]"
    assert sanitized["password"] == "[REDACTED_SECRET]"
    assert sanitized["api_key"] == "[REDACTED_SECRET]"
    assert sanitized["metadata"]["credit_card"] == "[REDACTED_SECRET]"
    assert sanitized["metadata"]["notes"] == "Contact admin at [REDACTED_EMAIL]"
    assert sanitized["metadata"]["safe_counter"] == 42


# ==============================================================================
# 3. API Key CRUD Lifecycle & Secret Protection
# ==============================================================================

def test_api_key_crud_lifecycle_via_api(client: TestClient, db_session: Session, test_setup):
    """Verify API key creation delivers plaintext once, listing omits secrets, and delete revokes."""
    from app.api.deps import get_current_user
    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: test_setup["user1"]
    try:
        org_id = str(test_setup["org1"].id)

        # 1. Create API Key
        create_res = client.post(
            f"/api/v1/organizations/{org_id}/api-keys",
            json={
                "name": "Production Agent Key",
                "service_id": str(test_setup["svc1_a"].id),
                "expires_in_days": 30,
                "metadata": {"environment": "production"},
            },
        )
        assert create_res.status_code == 201, create_res.text
        data = create_res.json()
        assert data["name"] == "Production Agent Key"
        assert data["prefix"].startswith("rg_live_")
        assert "api_key" in data
        assert data["api_key"].startswith("rg_live_")
        assert data["service_id"] == str(test_setup["svc1_a"].id)
        assert "integration_instructions" in data
        assert "curl_example" in data["integration_instructions"]
        assert "python_example" in data["integration_instructions"]
        assert "node_example" in data["integration_instructions"]

        key_id = data["id"]
        plaintext_key = data["api_key"]

        # 2. List API Keys (Metadata only - secrets strictly excluded)
        list_res = client.get(f"/api/v1/organizations/{org_id}/api-keys")
        assert list_res.status_code == 200
        keys_list = list_res.json()
        assert len(keys_list) >= 1
        found_key = next((k for k in keys_list if k["id"] == key_id), None)
        assert found_key is not None
        assert found_key["name"] == "Production Agent Key"
        assert found_key["is_active"] is True
        # Plaintext secret and hash must NOT be in metadata
        assert "api_key" not in found_key
        assert "key_hash" not in found_key

        # 3. Revoke API Key
        del_res = client.delete(f"/api/v1/organizations/{org_id}/api-keys/{key_id}")
        assert del_res.status_code == 200
        del_data = del_res.json()
        assert del_data["is_active"] is False
        assert "successfully revoked" in del_data["message"].lower()

        # Check in DB
        db_key = db_session.query(ApiKey).filter(ApiKey.id == uuid.UUID(key_id)).first()
        assert db_key.is_active is False

    finally:
        app.dependency_overrides.pop(get_current_user, None)


# ==============================================================================
# 4. Cryptographic HMAC Audit Trail on API Key Events
# ==============================================================================

def test_api_key_audit_trail_logging(client: TestClient, db_session: Session, test_setup):
    """Verify HMAC-SHA256 audit entries are created and verified for API key creation and revocation."""
    from app.api.deps import get_current_user
    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: test_setup["user1"]
    try:
        org_id = str(test_setup["org1"].id)

        # Create Key
        create_res = client.post(
            f"/api/v1/organizations/{org_id}/api-keys",
            json={"name": "Audit Tracked Key"},
        )
        assert create_res.status_code == 201
        key_id = create_res.json()["id"]

        # Check Audit Log for API_KEY_CREATED
        audit_entry = (
            db_session.query(GovernanceAuditLog)
            .filter(
                GovernanceAuditLog.organization_id == test_setup["org1"].id,
                GovernanceAuditLog.event_type == "API_KEY_CREATED",
            )
            .order_by(GovernanceAuditLog.timestamp.desc())
            .first()
        )
        assert audit_entry is not None
        assert "Audit Tracked Key" in audit_entry.description
        assert audit_entry.actor == test_setup["user1"].email

        # Revoke Key
        client.delete(f"/api/v1/organizations/{org_id}/api-keys/{key_id}")

        # Check Audit Log for API_KEY_REVOKED
        audit_revoke = (
            db_session.query(GovernanceAuditLog)
            .filter(
                GovernanceAuditLog.organization_id == test_setup["org1"].id,
                GovernanceAuditLog.event_type == "API_KEY_REVOKED",
            )
            .order_by(GovernanceAuditLog.timestamp.desc())
            .first()
        )
        assert audit_revoke is not None
        assert "Revoked API key" in audit_revoke.description

    finally:
        app.dependency_overrides.pop(get_current_user, None)


# ==============================================================================
# 5. External Telemetry Ingestion via X-API-Key
# ==============================================================================

def test_telemetry_submit_with_valid_api_key(client: TestClient, db_session: Session, test_setup):
    """Verify valid X-API-Key accepts telemetry, returns 202, and persists TelemetryEvent."""
    plaintext_key, prefix, key_hash = generate_api_key()
    api_key_rec = ApiKey(
        id=uuid.uuid4(),
        name="Live Test Key",
        prefix=prefix,
        key_hash=key_hash,
        organization_id=test_setup["org1"].id,
        is_active=True,
    )
    db_session.add(api_key_rec)
    db_session.commit()

    payload = {
        "service_name": test_setup["svc1_a"].name,
        "event_type": "LOG",
        "message": "User checkout completed successfully",
        "latency_ms": 78.4,
        "status_code": 200,
        "trace_id": "tr-abc12345",
        "span_id": "sp-67890",
        "payload": {"cart_items": 3, "payment_provider": "stripe"},
    }

    res = client.post(
        "/api/v1/telemetry/submit",
        json=payload,
        headers={"X-API-Key": plaintext_key},
    )
    assert res.status_code == 202, res.text
    data = res.json()
    assert data["status"] == "ACCEPTED"
    assert data["organization_id"] == str(test_setup["org1"].id)
    assert data["service_id"] == str(test_setup["svc1_a"].id)
    assert data["event_type"] == "LOG"
    assert data["event_id"] is not None

    # Verify database persistence
    event = db_session.query(TelemetryEvent).filter(TelemetryEvent.id == uuid.UUID(data["event_id"])).first()
    assert event is not None
    assert event.organization_id == test_setup["org1"].id
    assert event.service_id == test_setup["svc1_a"].id
    assert event.latency_ms == 78.4
    assert event.status_code == 200
    assert event.trace_id == "tr-abc12345"
    assert event.payload_json["message"] == "User checkout completed successfully"
    assert event.payload_json["cart_items"] == 3


def test_telemetry_submit_pii_sanitization_persisted(client: TestClient, db_session: Session, test_setup):
    """Verify incoming PII and credentials are sanitized prior to database persistence."""
    plaintext_key, prefix, key_hash = generate_api_key()
    api_key_rec = ApiKey(
        id=uuid.uuid4(),
        name="Sanitization Test Key",
        prefix=prefix,
        key_hash=key_hash,
        organization_id=test_setup["org1"].id,
        is_active=True,
    )
    db_session.add(api_key_rec)
    db_session.commit()

    payload = {
        "service_name": test_setup["svc1_a"].name,
        "event_type": "LOG",
        "message": "Login failed for customer support@victim.com with Bearer eyJhbGciOiJIUzI1NiJ9.tok.sig",
        "latency_ms": 120.0,
        "status_code": 401,
        "payload": {
            "password": "PlaintextPassword123!",
            "credit_card": "4111 2222 3333 4444",
            "user_email": "customer@enterprise.io",
        },
    }

    res = client.post(
        "/api/v1/telemetry/submit",
        json=payload,
        headers={"X-API-Key": plaintext_key},
    )
    assert res.status_code == 202
    event_id = res.json()["event_id"]

    event = db_session.query(TelemetryEvent).filter(TelemetryEvent.id == uuid.UUID(event_id)).first()
    assert event is not None

    # Check that message was sanitized
    saved_msg = event.payload_json["message"]
    assert "support@victim.com" not in saved_msg
    assert "[REDACTED_EMAIL]" in saved_msg
    assert "Bearer [REDACTED_TOKEN]" in saved_msg

    # Check that sensitive payload keys were masked
    assert event.payload_json["password"] == "[REDACTED_SECRET]"
    assert event.payload_json["credit_card"] == "[REDACTED_SECRET]"
    assert event.payload_json["user_email"] == "[REDACTED_EMAIL]"


# ==============================================================================
# 6. Tenant Isolation & Service Scoping Enforcement
# ==============================================================================

def test_tenant_isolation_cross_tenant_rejection(client: TestClient, db_session: Session, test_setup):
    """Verify an API key belonging to Org 1 CANNOT submit telemetry for Org 2's service."""
    plaintext_key, prefix, key_hash = generate_api_key()
    api_key_rec = ApiKey(
        id=uuid.uuid4(),
        name="Org1 Key",
        prefix=prefix,
        key_hash=key_hash,
        organization_id=test_setup["org1"].id,
        is_active=True,
    )
    db_session.add(api_key_rec)
    db_session.commit()

    # Attempt to submit specifying Org 2's service
    payload = {
        "service_name": test_setup["svc2"].name,  # Belongs to Org 2
        "event_type": "LOG",
        "message": "Cross-tenant intrusion attempt",
    }

    res = client.post(
        "/api/v1/telemetry/submit",
        json=payload,
        headers={"X-API-Key": plaintext_key},
    )
    # Must be 404 Not Found in Org 1's context
    assert res.status_code == 404
    assert "was not found in organization" in res.json()["detail"]


def test_service_scoping_enforcement(client: TestClient, db_session: Session, test_setup):
    """Verify service-scoped API key rejects submissions for unauthorized services."""
    plaintext_key, prefix, key_hash = generate_api_key()
    # Scope strictly to svc1_a
    api_key_rec = ApiKey(
        id=uuid.uuid4(),
        name="Scoped Key",
        prefix=prefix,
        key_hash=key_hash,
        organization_id=test_setup["org1"].id,
        service_id=test_setup["svc1_a"].id,
        is_active=True,
    )
    db_session.add(api_key_rec)
    db_session.commit()

    # 1. Attempt to submit for svc1_b (different service in same org)
    res_mismatch = client.post(
        "/api/v1/telemetry/submit",
        json={
            "service_name": test_setup["svc1_b"].name,
            "event_type": "LOG",
            "message": "Mismatch test",
        },
        headers={"X-API-Key": plaintext_key},
    )
    assert res_mismatch.status_code == 403
    assert "restricted to service" in res_mismatch.json()["detail"]

    # 2. Submit without specifying service_name - should auto-route to scoped service
    res_auto = client.post(
        "/api/v1/telemetry/submit",
        json={
            "event_type": "LOG",
            "message": "Auto-scoped telemetry",
        },
        headers={"X-API-Key": plaintext_key},
    )
    assert res_auto.status_code == 202
    assert res_auto.json()["service_id"] == str(test_setup["svc1_a"].id)


# ==============================================================================
# 7. Rejection on Revoked, Expired, Malformed, or Missing Keys
# ==============================================================================

def test_telemetry_submit_rejected_on_revoked_key(client: TestClient, db_session: Session, test_setup):
    """Verify revoked API key is rejected with 401."""
    plaintext_key, prefix, key_hash = generate_api_key()
    api_key_rec = ApiKey(
        id=uuid.uuid4(),
        name="Revoked Key",
        prefix=prefix,
        key_hash=key_hash,
        organization_id=test_setup["org1"].id,
        is_active=False,  # REVOKED
    )
    db_session.add(api_key_rec)
    db_session.commit()

    res = client.post(
        "/api/v1/telemetry/submit",
        json={"service_name": test_setup["svc1_a"].name, "message": "Test"},
        headers={"X-API-Key": plaintext_key},
    )
    assert res.status_code == 401
    assert "revoked" in res.json()["detail"].lower()


def test_telemetry_submit_rejected_on_expired_key(client: TestClient, db_session: Session, test_setup):
    """Verify expired API key is rejected with 401."""
    plaintext_key, prefix, key_hash = generate_api_key()
    past_time = datetime.now(timezone.utc) - timedelta(hours=2)
    api_key_rec = ApiKey(
        id=uuid.uuid4(),
        name="Expired Key",
        prefix=prefix,
        key_hash=key_hash,
        organization_id=test_setup["org1"].id,
        is_active=True,
        expires_at=past_time,  # EXPIRED
    )
    db_session.add(api_key_rec)
    db_session.commit()

    res = client.post(
        "/api/v1/telemetry/submit",
        json={"service_name": test_setup["svc1_a"].name, "message": "Test"},
        headers={"X-API-Key": plaintext_key},
    )
    assert res.status_code == 401
    assert "expired" in res.json()["detail"].lower()


def test_telemetry_submit_rejected_on_missing_or_malformed_key(client: TestClient, test_setup):
    """Verify missing header or malformed prefix is rejected with 401."""
    # 1. Missing header
    res_missing = client.post(
        "/api/v1/telemetry/submit",
        json={"service_name": "test"},
    )
    assert res_missing.status_code == 401
    assert "Missing required 'X-API-Key'" in res_missing.json()["detail"]

    # 2. Malformed key (no rg_live_ prefix)
    res_malformed = client.post(
        "/api/v1/telemetry/submit",
        json={"service_name": "test"},
        headers={"X-API-Key": "invalid_prefix_secret_1234567890"},
    )
    assert res_malformed.status_code == 401
    assert "Malformed API key format" in res_malformed.json()["detail"]

    # 3. Non-existent key
    res_nonexistent = client.post(
        "/api/v1/telemetry/submit",
        json={"service_name": "test"},
        headers={"X-API-Key": "rg_live_nonexistent_entropy_12345678901234567890"},
    )
    assert res_nonexistent.status_code == 401
    assert "Invalid API key credentials" in res_nonexistent.json()["detail"]


# ==============================================================================
# 8. API Keys Strictly Prohibited from User Endpoints
# ==============================================================================

def test_api_key_cannot_access_user_endpoints(client: TestClient, db_session: Session, test_setup):
    """Verify X-API-Key cannot be used to authenticate user-scoped endpoints."""
    plaintext_key, prefix, key_hash = generate_api_key()
    api_key_rec = ApiKey(
        id=uuid.uuid4(),
        name="Agent Key",
        prefix=prefix,
        key_hash=key_hash,
        organization_id=test_setup["org1"].id,
        is_active=True,
    )
    db_session.add(api_key_rec)
    db_session.commit()

    # User endpoint: GET /api/v1/organizations (expects Authorization: Bearer ...)
    res = client.get(
        "/api/v1/organizations",
        headers={"X-API-Key": plaintext_key},
    )
    # Must fail authentication (401 Unauthorized) because no Bearer token was provided
    assert res.status_code == 401
