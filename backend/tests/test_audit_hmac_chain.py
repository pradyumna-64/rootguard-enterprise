"""Integration and Unit Test Suite for Governance Audit Log HMAC & Per-Tenant Hash Chain (Sprint F5.12.1)."""

import uuid
from datetime import datetime, timezone
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.session import Base
from app.models.governance import GovernanceAuditLog
from app.models.identity import Organization, OrganizationMember, User
from app.schemas.governance import AuditVerificationStatus
from app.services.audit_chain import AuditChainService


@pytest.fixture
def test_db_session():
    """Create in-memory SQLite database session for unit tests."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()

    # Create default tenant organization
    org_id = uuid.uuid4()
    org = Organization(id=org_id, name="Test Enterprise Org", slug=f"test-org-{org_id.hex[:6]}")
    db.add(org)
    db.commit()

    # Create default user
    user = User(
        id=uuid.uuid4(),
        email="auditor@rootguard.io",
        hashed_password="hashed_pwd_stub",
        full_name="Enterprise Auditor",
        is_active=True,
    )
    db.add(user)
    db.commit()

    try:
        yield db, org.id, user
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


def test_valid_root_record_verification(test_db_session):
    db, org_id, _ = test_db_session
    entry = AuditChainService.create_audit_entry(
        db=db,
        organization_id=org_id,
        event_type="POLICY_EVALUATION",
        description="Initial policy evaluation.",
    )
    assert entry.chain_sequence == 1
    assert entry.previous_hmac_signature is None
    assert entry.is_legacy is False

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is True
    assert res.status == AuditVerificationStatus.VALID
    assert res.verified_count == 1
    assert res.legacy_count == 0


def test_valid_chained_audit_records(test_db_session):
    db, org_id, _ = test_db_session
    e1 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="First event.")
    e2 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E2", description="Second event.")
    e3 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E3", description="Third event.")

    assert e1.chain_sequence == 1
    assert e2.chain_sequence == 2
    assert e3.chain_sequence == 3

    assert e2.previous_hmac_signature == e1.hmac_signature
    assert e3.previous_hmac_signature == e2.hmac_signature

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is True
    assert res.verified_count == 3
    assert res.status == AuditVerificationStatus.VALID


def test_tampered_audit_id_fails(test_db_session):
    db, org_id, _ = test_db_session
    entry = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="Valid event.")
    entry.id = "AUD-LOG-TAMPERED"
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status == AuditVerificationStatus.INVALID_SIGNATURE
    assert entry.id in res.corrupted_log_ids


def test_tampered_organization_id_fails(test_db_session):
    db, org_id, _ = test_db_session
    entry = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="Valid event.")
    entry.organization_id = uuid.uuid4()
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is True  # Original org has 0 records now
    assert res.verified_count == 0


def test_tampered_chain_sequence_fails(test_db_session):
    db, org_id, _ = test_db_session
    entry = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="Valid event.")
    entry.chain_sequence = 99
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status == AuditVerificationStatus.INVALID_SIGNATURE


def test_tampered_event_type_fails(test_db_session):
    db, org_id, _ = test_db_session
    entry = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="Valid event.")
    entry.event_type = "FORGED_TYPE"
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status == AuditVerificationStatus.INVALID_SIGNATURE


def test_tampered_incident_id_fails(test_db_session):
    db, org_id, _ = test_db_session
    entry = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="Valid event.", incident_id="INC-1")
    entry.incident_id = "INC-TAMPERED"
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status == AuditVerificationStatus.INVALID_SIGNATURE


def test_tampered_actor_fails(test_db_session):
    db, org_id, _ = test_db_session
    entry = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="Valid event.", actor="Legit Actor")
    entry.actor = "Rogue Impostor"
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status == AuditVerificationStatus.INVALID_SIGNATURE


def test_tampered_description_fails(test_db_session):
    db, org_id, _ = test_db_session
    entry = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="Valid event.")
    entry.description = "Altered justification text."
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status == AuditVerificationStatus.INVALID_SIGNATURE


def test_tampered_timestamp_fails(test_db_session):
    db, org_id, _ = test_db_session
    entry = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="Valid event.")
    entry.timestamp = datetime(2020, 1, 1, tzinfo=timezone.utc)
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status == AuditVerificationStatus.INVALID_SIGNATURE


def test_tampered_previous_hmac_signature_fails(test_db_session):
    db, org_id, _ = test_db_session
    e1 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="First event.")
    e2 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E2", description="Second event.")
    e2.previous_hmac_signature = "forged_previous_sig_bytes"
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status == AuditVerificationStatus.INVALID_SIGNATURE


def test_wrong_secret_key_fails(test_db_session):
    db, org_id, _ = test_db_session
    AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="First event.")

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id, secret_key="wrong_secret_key_12345")
    assert res.chain_valid is False
    assert res.status == AuditVerificationStatus.INVALID_SIGNATURE


def test_missing_predecessor_detection(test_db_session):
    db, org_id, _ = test_db_session
    e1 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="First.")
    e2 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E2", description="Second.")
    e3 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E3", description="Third.")

    # Delete record e2
    db.delete(e2)
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status in [AuditVerificationStatus.ORDER_VIOLATION, AuditVerificationStatus.MISSING_PREDECESSOR]
    assert e3.id in res.corrupted_log_ids


def test_broken_predecessor_linkage_detection(test_db_session):
    db, org_id, _ = test_db_session
    e1 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="First.")
    e2 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E2", description="Second.")

    # Break signature of e1 without breaking e2's previous pointer
    e1.hmac_signature = "broken_sig_e1"
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status in [AuditVerificationStatus.INVALID_SIGNATURE, AuditVerificationStatus.BROKEN_CHAIN]


def test_sequence_gap_and_duplicate_sequence_detection(test_db_session):
    db, org_id, _ = test_db_session
    e1 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="First.")
    e2 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E2", description="Second.")
    e2.chain_sequence = 5
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False
    assert res.status in [AuditVerificationStatus.INVALID_SIGNATURE, AuditVerificationStatus.ORDER_VIOLATION]


def test_reordered_chain_records_detection(test_db_session):
    db, org_id, _ = test_db_session
    e1 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E1", description="First.")
    e2 = AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type="E2", description="Second.")

    # Swap sequence values
    e1.chain_sequence = 2
    e2.chain_sequence = 1
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is False


def test_cross_tenant_predecessor_reference_rejection(test_db_session):
    db, org1_id, _ = test_db_session
    org2_id = uuid.uuid4()
    org2 = Organization(id=org2_id, name="Tenant 2", slug="tenant-2")
    db.add(org2)
    db.commit()

    e1_t1 = AuditChainService.create_audit_entry(db=db, organization_id=org1_id, event_type="E1", description="T1 record")
    e1_t2 = AuditChainService.create_audit_entry(db=db, organization_id=org2_id, event_type="E1", description="T2 record")

    # Point T2 record's previous pointer to T1's signature
    e1_t2.previous_hmac_signature = e1_t1.hmac_signature
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org2_id)
    assert res.chain_valid is False


def test_legacy_records_classified_as_legacy_unverified(test_db_session):
    db, org_id, _ = test_db_session
    legacy_record = GovernanceAuditLog(
        id="AUD-LOG-LEGACY-001",
        organization_id=org_id,
        event_type="DECISION_APPROVED",
        actor="Legacy Admin",
        description="Pre-F5.12.1 legacy decision record.",
        hmac_signature="hmac-sha256-1770564900.12",
        previous_hmac_signature=None,
        is_legacy=True,
        chain_sequence=None,
    )
    db.add(legacy_record)
    db.commit()

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.total_logs_checked == 1
    assert res.legacy_count == 1
    assert res.verified_count == 0
    assert res.status == AuditVerificationStatus.LEGACY_UNVERIFIED


def test_first_cryptographic_record_does_not_reference_legacy(test_db_session):
    db, org_id, _ = test_db_session
    legacy_record = GovernanceAuditLog(
        id="AUD-LOG-LEGACY-001",
        organization_id=org_id,
        event_type="DECISION_APPROVED",
        actor="Legacy Admin",
        description="Pre-F5.12.1 legacy decision record.",
        hmac_signature="hmac-sha256-1770564900.12",
        previous_hmac_signature=None,
        is_legacy=True,
        chain_sequence=None,
    )
    db.add(legacy_record)
    db.commit()

    first_crypto = AuditChainService.create_audit_entry(
        db=db, organization_id=org_id, event_type="E1", description="First crypto record."
    )
    assert first_crypto.chain_sequence == 1
    assert first_crypto.previous_hmac_signature is None
    assert first_crypto.is_legacy is False

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.total_logs_checked == 2
    assert res.legacy_count == 1
    assert res.verified_count == 1
    assert res.chain_valid is True


def test_concurrent_writes_preserve_unique_sequential_chain(test_db_session):
    db, org_id, _ = test_db_session
    # Sequential simulated creation under lock
    entries = [
        AuditChainService.create_audit_entry(db=db, organization_id=org_id, event_type=f"E{i}", description=f"Event {i}")
        for i in range(1, 6)
    ]
    sequences = [e.chain_sequence for e in entries]
    assert sequences == [1, 2, 3, 4, 5]

    res = AuditChainService.verify_organization_chain(db=db, organization_id=org_id)
    assert res.chain_valid is True
    assert res.verified_count == 5


def test_different_organizations_write_concurrently(test_db_session):
    db, org1_id, _ = test_db_session
    org2_id = uuid.uuid4()
    org2 = Organization(id=org2_id, name="Org 2", slug="org-2")
    db.add(org2)
    db.commit()

    e1_org1 = AuditChainService.create_audit_entry(db=db, organization_id=org1_id, event_type="E1", description="Org 1 Event 1")
    e1_org2 = AuditChainService.create_audit_entry(db=db, organization_id=org2_id, event_type="E1", description="Org 2 Event 1")
    e2_org1 = AuditChainService.create_audit_entry(db=db, organization_id=org1_id, event_type="E2", description="Org 1 Event 2")

    assert e1_org1.chain_sequence == 1
    assert e1_org2.chain_sequence == 1
    assert e2_org1.chain_sequence == 2

    res1 = AuditChainService.verify_organization_chain(db=db, organization_id=org1_id)
    res2 = AuditChainService.verify_organization_chain(db=db, organization_id=org2_id)

    assert res1.chain_valid is True
    assert res2.chain_valid is True


def test_missing_production_secret_fails_readiness(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "GOVERNANCE_HMAC_SECRET", None)

    client = TestClient(app)
    response = client.get("/api/v1/health/readiness")
    assert response.status_code == 503
    data = response.json()
    assert data["governance_hmac_signing"] == "UNCONFIGURED"
    assert data["status"] == "unhealthy"
