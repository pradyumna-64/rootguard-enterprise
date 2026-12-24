"""Stage 1A.2.1 socket-free tests for remediation state machine, deadline schema, and configuration."""

from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import uuid

from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest

import app.api.v1.remediation as remediation_api
from app.core.config import Settings
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.remediation import (
    ALLOWED_REMEDIATION_STATE_TRANSITIONS,
    HealthVerificationStatus,
    RemediationExecutionRecord,
    RemediationExecutionStatus,
    TERMINAL_REMEDIATION_STATUSES,
    is_valid_remediation_transition,
)
from app.schemas.remediation import RemediationExecutionResponse


def test_existing_remediation_record_allows_null_deadline_and_persists_datetime(db_session):
    org = Organization(name="Schema Org", slug=f"schema-org-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.flush()

    legacy_rec = RemediationExecutionRecord(
        id=f"REM-NULL-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id="INC-1001",
        remediation_plan_id="PLAN-1",
        governance_request_id="GOV-1",
        status="PENDING",
    )
    db_session.add(legacy_rec)
    db_session.commit()
    db_session.refresh(legacy_rec)

    assert legacy_rec.verification_deadline_at is None
    assert legacy_rec.status == RemediationExecutionStatus.PENDING

    deadline = datetime.now(timezone.utc) + timedelta(seconds=120)
    verifying_rec = RemediationExecutionRecord(
        id=f"REM-DL-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id="INC-1002",
        remediation_plan_id="PLAN-2",
        governance_request_id="GOV-2",
        status=RemediationExecutionStatus.VERIFYING.value,
        health_verification_status=HealthVerificationStatus.PENDING.value,
        verification_started_at=datetime.now(timezone.utc),
        verification_deadline_at=deadline,
    )
    db_session.add(verifying_rec)
    db_session.commit()
    db_session.refresh(verifying_rec)

    assert verifying_rec.verification_deadline_at is not None


def test_remediation_response_schema_preserves_existing_fields_and_serializes_optional_deadline(
    db_session,
):
    org = Organization(name="Resp Org", slug=f"resp-org-{uuid.uuid4().hex[:6]}")
    user = User(
        email=f"rem-schema-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password="hash",
        full_name="Schema Tester",
        is_active=True,
    )
    db_session.add_all([org, user])
    db_session.flush()

    role = Role(name="Owner", code="owner", organization_id=org.id)
    db_session.add(role)
    db_session.flush()
    db_session.add(OrganizationMember(organization_id=org.id, user_id=user.id, role_id=role.id))

    deadline = datetime.now(timezone.utc) + timedelta(seconds=120)
    null_rec = RemediationExecutionRecord(
        id=f"REM-RNULL-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id="INC-2001",
        remediation_plan_id="PLAN-1",
        governance_request_id="GOV-1",
        status="SUCCESS",
        health_verification_status="PASSED",
        health_score_post=96.0,
    )
    deadline_rec = RemediationExecutionRecord(
        id=f"REM-RDL-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id="INC-2002",
        remediation_plan_id="PLAN-2",
        governance_request_id="GOV-2",
        status="VERIFYING",
        health_verification_status="PENDING",
        verification_started_at=datetime.now(timezone.utc),
        verification_deadline_at=deadline,
    )
    db_session.add_all([null_rec, deadline_rec])
    db_session.commit()
    db_session.refresh(user)

    null_resp = remediation_api.get_remediation_execution_by_id(
        execution_id=null_rec.id, current_user=user, db=db_session
    )
    assert isinstance(null_resp, RemediationExecutionResponse)
    assert null_resp.id == null_rec.id
    assert null_resp.status == "SUCCESS"
    assert null_resp.health_verification_status == "PASSED"
    assert null_resp.health_score_post == 96.0
    assert null_resp.verification_deadline_at is None
    assert null_resp.retry_count == 0
    assert null_resp.max_retries == 3

    dl_resp = remediation_api.get_remediation_execution_by_id(
        execution_id=deadline_rec.id, current_user=user, db=db_session
    )
    assert dl_resp.verification_deadline_at is not None
    assert dl_resp.verification_deadline_at.replace(tzinfo=None) == deadline.replace(tzinfo=None)

    listed = remediation_api.list_remediation_executions(current_user=user, db=db_session)
    by_id = {item.id: item for item in listed}
    assert by_id[null_rec.id].verification_deadline_at is None
    assert by_id[deadline_rec.id].verification_deadline_at is not None


def test_remediation_verification_window_setting_default_override_and_validation(monkeypatch):
    monkeypatch.delenv("REMEDIATION_VERIFICATION_WINDOW_SECONDS", raising=False)
    monkeypatch.delenv("REMEDIATION_VERIFICATION_MIN_SAMPLES", raising=False)
    monkeypatch.delenv("REMEDIATION_VERIFICATION_MIN_REQUEST_VOLUME", raising=False)
    default_cfg = Settings(_env_file=None)
    assert default_cfg.REMEDIATION_VERIFICATION_WINDOW_SECONDS == 120
    assert default_cfg.REMEDIATION_VERIFICATION_MIN_SAMPLES == 3
    assert default_cfg.REMEDIATION_VERIFICATION_MIN_REQUEST_VOLUME == 3

    monkeypatch.setenv("REMEDIATION_VERIFICATION_WINDOW_SECONDS", "45")
    monkeypatch.setenv("REMEDIATION_VERIFICATION_MIN_SAMPLES", "5")
    monkeypatch.setenv("REMEDIATION_VERIFICATION_MIN_REQUEST_VOLUME", "25")
    env_cfg = Settings(_env_file=None)
    assert env_cfg.REMEDIATION_VERIFICATION_WINDOW_SECONDS == 45
    assert env_cfg.REMEDIATION_VERIFICATION_MIN_SAMPLES == 5
    assert env_cfg.REMEDIATION_VERIFICATION_MIN_REQUEST_VOLUME == 25

    for invalid in ("0", "-1", "-120", "3601"):
        monkeypatch.setenv("REMEDIATION_VERIFICATION_WINDOW_SECONDS", invalid)
        with pytest.raises(ValueError):
            Settings(_env_file=None)
    monkeypatch.delenv("REMEDIATION_VERIFICATION_WINDOW_SECONDS", raising=False)

    for invalid in ("0", "-1", "1001"):
        monkeypatch.setenv("REMEDIATION_VERIFICATION_MIN_SAMPLES", invalid)
        with pytest.raises(ValueError):
            Settings(_env_file=None)
    monkeypatch.delenv("REMEDIATION_VERIFICATION_MIN_SAMPLES", raising=False)

    for invalid in ("0", "-1", "1000001"):
        monkeypatch.setenv("REMEDIATION_VERIFICATION_MIN_REQUEST_VOLUME", invalid)
        with pytest.raises(ValueError):
            Settings(_env_file=None)


def test_remediation_status_and_health_verification_enums_and_transitions():
    assert [s.value for s in RemediationExecutionStatus] == [
        "PENDING",
        "QUEUED",
        "EXECUTING",
        "VERIFYING",
        "SUCCESS",
        "FAILED",
        "FAILED_ROLLBACK",
    ]
    assert [h.value for h in HealthVerificationStatus] == [
        "PENDING",
        "PASSED",
        "FAILED",
        "UNVERIFIED",
    ]
    assert TERMINAL_REMEDIATION_STATUSES == frozenset({"SUCCESS", "FAILED", "FAILED_ROLLBACK"})
    assert set(ALLOWED_REMEDIATION_STATE_TRANSITIONS.keys()) == {
        s.value for s in RemediationExecutionStatus
    }

    assert is_valid_remediation_transition("PENDING", "EXECUTING") is True
    assert is_valid_remediation_transition("EXECUTING", "VERIFYING") is True
    assert is_valid_remediation_transition("VERIFYING", "SUCCESS") is True
    assert is_valid_remediation_transition("VERIFYING", "FAILED_ROLLBACK") is True
    assert is_valid_remediation_transition("VERIFYING", "FAILED") is True
    assert is_valid_remediation_transition("FAILED", "PENDING") is True
    assert is_valid_remediation_transition("FAILED_ROLLBACK", "PENDING") is True

    # SUCCESS is strictly terminal and cannot roll back or retry; PENDING cannot skip EXECUTING
    assert is_valid_remediation_transition("SUCCESS", "PENDING") is False
    assert is_valid_remediation_transition("SUCCESS", "FAILED_ROLLBACK") is False
    assert is_valid_remediation_transition("PENDING", "SUCCESS") is False


def test_migration_020_links_from_019_and_is_reversible(monkeypatch):
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "migrations" / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "migrations"))

    script = ScriptDirectory.from_config(alembic_cfg)
    heads = script.get_heads()
    assert heads == ["020_remediation_deadline"]

    rev = script.get_revision("020_remediation_deadline")
    assert rev.down_revision == "019_api_keys_schema"

    mig_path = backend_dir / "migrations" / "versions" / "020_remediation_deadline.py"
    spec = importlib.util.spec_from_file_location("mig_020", mig_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    recorded_ops = []

    class _FakeOp:
        def add_column(self, table, col):
            recorded_ops.append(("add_column", table, col.name, col.nullable))

        def create_index(self, name, table, cols):
            recorded_ops.append(("create_index", name, table, tuple(cols)))

        def drop_index(self, name, table_name=None):
            recorded_ops.append(("drop_index", name, table_name))

        def drop_column(self, table, col_name):
            recorded_ops.append(("drop_column", table, col_name))

    monkeypatch.setattr(mod, "op", _FakeOp())
    mod.upgrade()
    mod.downgrade()

    assert recorded_ops == [
        ("add_column", "remediation_execution_records", "verification_deadline_at", True),
        (
            "create_index",
            "ix_rem_exec_verification_deadline_at",
            "remediation_execution_records",
            ("verification_deadline_at",),
        ),
        ("drop_index", "ix_rem_exec_verification_deadline_at", "remediation_execution_records"),
        ("drop_column", "remediation_execution_records", "verification_deadline_at"),
    ]
