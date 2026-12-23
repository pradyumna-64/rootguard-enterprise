"""Stage 0.6B.2 focused, socket-free security regression tests for strictly read-only public demo.

Covers:
A. Registration gating, login/refresh/logout preservation, and bounded monotonic login rate limiting.
B. Opt-in public demo provisioning, credential validation, idempotency, and conflict fail-safes.
C. Tenant isolation and write protection across all mutating endpoints + APIRoute RequirePermission wiring.
D. Safe read-only access including non-mutating SLO evaluations and audit-chain verification.
E. Production safeguards (registration off, demo opt-in, /api/v1/demo/seed blocked).

Uses in-memory SQLite `db_session`, `Settings(_env_file=None)`, and `_run_async` without
TestClient or ASGITransport loopback sockets.
"""

from datetime import datetime, timedelta, timezone
import logging
from types import SimpleNamespace
import uuid

from fastapi import HTTPException
from fastapi.routing import APIRoute
import pytest

import app.api.v1.ai as ai_api
import app.api.v1.api_keys as api_keys_api
import app.api.v1.auth as auth_api
import app.api.v1.business_flows as business_flows_api
import app.api.v1.demo as demo_api
import app.api.v1.environments as environments_api
import app.api.v1.governance as governance_api
import app.api.v1.incidents as incidents_api
import app.api.v1.intelligence as intelligence_api
import app.api.v1.organizations as organizations_api
import app.api.v1.post_mortem as post_mortem_api
import app.api.v1.projects as projects_api
import app.api.v1.remediation as remediation_api
import app.api.v1.service_connections as service_connections_api
import app.api.v1.services as services_api
import app.api.v1.slo as slo_api
import app.api.v1.telemetry as telemetry_api
import app.api.v1.topology as topology_api
import app.api.v1.users as users_api
import app.api.v1.webhook as webhook_api
import app.core.config as config_mod
import app.db.init_db as init_db_mod
import app.main as app_main
from app.api.deps import (
    RequirePermission,
    get_api_key_context,
    has_demo_viewer_restriction,
    resolve_authorized_organization_id,
)
from app.core.config import Settings, validate_demo_account_settings
from app.core.security import get_password_hash, verify_password
from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
from app.models.identity import Organization, OrganizationMember, Permission, Role, User
from app.models.incident import IncidentRecord
from app.models.intelligence import (
    CrossDomainCorrelationRecord,
    ReliabilityScoreSnapshotRecord,
)
from app.models.post_mortem import PreventiveGuardrailRecord
from app.models.project_management import (
    BusinessFlow,
    Environment,
    Project,
    Service,
    ServiceConnection,
)
from app.models.remediation import RemediationExecutionRecord
from app.models.slo import (
    ErrorBudgetEvaluationRecord,
    ReliabilityPolicyRecord,
    SLODefinitionRecord,
)
from app.models.telemetry import TelemetrySource
from app.schemas.ai import ContextVerifyRequest
from app.schemas.governance import GovernanceDecisionRequest
from app.schemas.identity import (
    OrganizationCreate,
    RefreshTokenRequest,
    UserCreate,
)
from app.schemas.incident import IncidentGeneratorVerifyRequest
from app.schemas.post_mortem import GuardrailDecisionRequest
from app.schemas.project_management import (
    BusinessFlowCreate,
    BusinessFlowUpdate,
    EnvironmentCreate,
    EnvironmentUpdate,
    ProjectCreate,
    ProjectUpdate,
    ServiceConnectionCreate,
    ServiceCreate,
)
from app.schemas.remediation import RemediationRetryRequest
from app.schemas.slo import ReliabilityPolicyDecisionRequest, SLODefinitionCreate
from app.schemas.telemetry import (
    BusinessFlowMappingRequest,
    ImpactVerifyRequest,
    RiskVerifyRequest,
    ServiceHealthVerifyRequest,
    TelemetryIngestRequest,
    TelemetrySourceCreate,
    TelemetrySourceUpdate,
)
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import DistributedEventBroker
from app.services.intelligence_correlation_service import IntelligenceCorrelationService
from app.services.reliability_policy_engine import ReliabilityPolicyEngine
from app.services.slo_engine import SloEngineService
from tests.test_phase1c_redis_and_workers import _run_async


STRONG_JWT = "stage06-jwt-signing-key-8K#mQ2$pLwX5vZ9nB3cF7hJ4!"
STRONG_HMAC = "stage06-hmac-audit-key-4V@dP7!nM2qW8xY6zA1sC5eR9tU!"
STRONG_DB_PW = "stage06-strong-pg-pw-9L!kM3#xR7vT"
STRONG_DEMO_PW = "DemoViewer!Secure#2026$ReadOnly99"


class _FakeRequest:
    """Minimal ASGI-free Request double for auth router rate-limiter testing."""

    def __init__(
        self,
        *,
        json_body: dict,
        client_host: str | None = "203.0.113.10",
        headers: dict[str, str] | None = None,
    ) -> None:
        self._json_body = json_body
        self.client = SimpleNamespace(host=client_host) if client_host is not None else None
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}

    async def json(self):
        return self._json_body

    async def form(self):
        return {}


@pytest.fixture(autouse=True)
def _reset_login_limiter():
    auth_api._login_rate_limiter.clear()
    yield
    auth_api._login_rate_limiter.clear()


def _configure_prod_demo_settings(
    monkeypatch,
    *,
    environment: str = "production",
    enabled: bool = True,
    demo_email: str = "demo-viewer@rootguard.example",
    demo_password: str = STRONG_DEMO_PW,
):
    for mod in (config_mod, init_db_mod, app_main, auth_api):
        target = getattr(mod, "settings", None)
        if target is None:
            continue
        monkeypatch.setattr(target, "ENVIRONMENT", environment)
        monkeypatch.setattr(target, "SECRET_KEY", STRONG_JWT)
        monkeypatch.setattr(target, "GOVERNANCE_HMAC_SECRET", STRONG_HMAC)
        monkeypatch.setattr(target, "ENABLE_PUBLIC_DEMO_ACCOUNT", enabled)
        monkeypatch.setattr(target, "DEMO_USER_EMAIL", demo_email)
        monkeypatch.setattr(target, "DEMO_USER_PASSWORD", demo_password)


def _seed_foreign_tenant(db):
    org = Organization(
        name="Foreign Tenant Corp",
        slug=f"foreign-tenant-{uuid.uuid4().hex[:6]}",
        is_demo=False,
    )
    db.add(org)
    db.flush()

    proj = Project(organization_id=org.id, name="Foreign App")
    db.add(proj)
    db.flush()

    env = Environment(project_id=proj.id, name="prod", environment_type="PROD")
    db.add(env)
    db.flush()

    svc = Service(
        environment_id=env.id,
        name="foreign-svc",
        service_type="MICROSERVICE",
        criticality="HIGH",
        health_status="HEALTHY",
    )
    svc2 = Service(
        environment_id=env.id,
        name="foreign-db",
        service_type="DATABASE",
        criticality="CRITICAL",
        health_status="HEALTHY",
    )
    db.add_all([svc, svc2])
    db.flush()

    flow = BusinessFlow(environment_id=env.id, name="foreign-flow", is_active=True)
    db.add(flow)
    db.flush()

    src = TelemetrySource(
        organization_id=org.id, name="foreign-src", source_type="OTLP", is_active=True
    )
    db.add(src)
    db.flush()

    slo = SLODefinitionRecord(
        id=f"SLO-FOR-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        service_id=str(svc.id),
        slo_name="Foreign Availability SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.9,
        minimum_sample_count=5,
        status="ACTIVE",
    )
    inc = IncidentRecord(
        id=f"INC-FOR-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        service_id=svc.id,
        service_name=svc.name,
        title="Foreign Outage",
        severity="HIGH",
        status="OPEN",
    )
    gov = GovernanceApprovalRequest(
        id=f"REQ-FOR-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        service_name=svc.name,
        remediation_plan_id="PLAN-FOR-1",
        action_title="Foreign Action",
        risk_level="LOW",
        sign_off_level="TEAM_LEAD",
        status="PENDING",
    )
    exec_rec = RemediationExecutionRecord(
        id=f"EXEC-FOR-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="PLAN-FOR-1",
        governance_request_id=gov.id,
        status="FAILED",
        current_step=0,
        total_steps=1,
        step_details=[],
    )
    policy = ReliabilityPolicyRecord(
        id=f"POL-FOR-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        slo_id=slo.id,
        policy_name="Foreign Policy",
        trigger_budget_status="BREACHING",
        action_type="FREEZE_DEPLOYMENTS",
        status="PROPOSED",
    )
    guardrail = PreventiveGuardrailRecord(
        id=f"GR-FOR-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        source_incident_id=inc.id,
        service_id=str(svc.id),
        rule_signature="sig-foreign",
        guardrail_name="Foreign Guardrail",
        metric_name="latency_ms",
        comparison_operator=">",
        threshold_value=500.0,
        rationale="Foreign rationale",
        expected_prevention_benefit="Prevent outage",
        confidence_score=0.9,
        risk_level="LOW",
        status="PROPOSED",
    )
    db.add_all([slo, inc, gov, exec_rec, policy, guardrail])
    db.commit()
    return {
        "org": org,
        "project": proj,
        "env": env,
        "service": svc,
        "service2": svc2,
        "flow": flow,
        "source": src,
        "slo": slo,
        "incident": inc,
        "governance": gov,
        "execution": exec_rec,
        "policy": policy,
        "guardrail": guardrail,
    }


# ---------------------------------------------------------------------------
# A. Registration and Authentication
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env", ["production", "staging", "PRODUCTION", "Staging"])
def test_registration_and_rate_limit_defaults_in_prod_and_staging(monkeypatch, env):
    monkeypatch.delenv("ALLOW_PUBLIC_REGISTRATION", raising=False)
    monkeypatch.delenv("ENABLE_LOGIN_RATE_LIMIT", raising=False)
    cfg = Settings(
        _env_file=None,
        ENVIRONMENT=env,
        SECRET_KEY=STRONG_JWT,
        GOVERNANCE_HMAC_SECRET=STRONG_HMAC,
        POSTGRES_PASSWORD=STRONG_DB_PW,
    )
    assert cfg.ALLOW_PUBLIC_REGISTRATION is False
    assert cfg.ENABLE_LOGIN_RATE_LIMIT is True


def test_registration_and_rate_limit_defaults_in_development(monkeypatch):
    monkeypatch.delenv("ALLOW_PUBLIC_REGISTRATION", raising=False)
    monkeypatch.delenv("ENABLE_LOGIN_RATE_LIMIT", raising=False)
    cfg = Settings(_env_file=None, ENVIRONMENT="development")
    assert cfg.ALLOW_PUBLIC_REGISTRATION is True
    assert cfg.ENABLE_LOGIN_RATE_LIMIT is False


def test_register_user_returns_403_when_disabled_and_allows_when_enabled(monkeypatch, db_session):
    monkeypatch.setattr(auth_api.settings, "ALLOW_PUBLIC_REGISTRATION", False)
    payload = UserCreate(
        email="blocked_signup@example.com",
        full_name="Blocked User",
        password="StrongPassword123!",
    )
    with pytest.raises(HTTPException) as exc_info:
        auth_api.register_user(user_in=payload, db=db_session)
    assert exc_info.value.status_code == 403
    assert "disabled" in exc_info.value.detail.lower()
    assert db_session.query(User).filter(User.email == payload.email).first() is None

    # Explicit enablement preserves existing registration + org owner provisioning flow
    monkeypatch.setattr(auth_api.settings, "ALLOW_PUBLIC_REGISTRATION", True)
    created = auth_api.register_user(user_in=payload, db=db_session)
    assert created.email == payload.email
    assert created.is_superuser is False
    assert len(created.memberships) == 1
    assert created.memberships[0].role.code == "owner"


def test_existing_user_login_refresh_profile_and_logout_work_when_registration_disabled(
    monkeypatch, db_session
):
    monkeypatch.setattr(auth_api.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(auth_api.settings, "SECRET_KEY", STRONG_JWT)
    monkeypatch.setattr(auth_api.settings, "GOVERNANCE_HMAC_SECRET", STRONG_HMAC)
    monkeypatch.setattr(auth_api.settings, "ALLOW_PUBLIC_REGISTRATION", False)
    monkeypatch.setattr(auth_api.settings, "ENABLE_LOGIN_RATE_LIMIT", False)

    user = User(
        email="existing_operator@example.com",
        hashed_password=get_password_hash(STRONG_DEMO_PW),
        full_name="Existing Operator",
        is_active=True,
        is_superuser=False,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token = _run_async(
        auth_api.login_user(
            request=_FakeRequest(
                json_body={"email": user.email, "password": STRONG_DEMO_PW}
            ),
            db=db_session,
        )
    )
    assert token.access_token
    assert token.refresh_token

    refreshed = auth_api.refresh_token(
        refresh_in=RefreshTokenRequest(refresh_token=token.refresh_token),
        db=db_session,
    )
    assert refreshed.access_token

    profile = users_api.get_current_user_profile(current_user=user, db=db_session)
    assert profile.email == user.email

    logout_res = auth_api.logout(
        refresh_in=RefreshTokenRequest(refresh_token=refreshed.refresh_token),
        current_user=user,
        db=db_session,
    )
    assert "logged out" in logout_res["message"].lower()


def test_login_rate_limiter_enforces_429_retry_after_window_expiry_and_lru_eviction(
    monkeypatch, db_session
):
    monkeypatch.setattr(auth_api.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(auth_api.settings, "SECRET_KEY", STRONG_JWT)
    monkeypatch.setattr(auth_api.settings, "ENABLE_LOGIN_RATE_LIMIT", True)
    monkeypatch.setattr(auth_api.settings, "LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(auth_api.settings, "LOGIN_RATE_LIMIT_WINDOW_SECONDS", 60)
    monkeypatch.setattr(auth_api.settings, "LOGIN_RATE_LIMIT_MAX_BUCKETS", 2)

    clock = {"now": 1000.0}
    monkeypatch.setattr(auth_api.time, "monotonic", lambda: clock["now"])

    user = User(
        email="real_account@example.com",
        hashed_password=get_password_hash(STRONG_DEMO_PW),
        full_name="Real Account",
        is_active=True,
        is_superuser=False,
    )
    db_session.add(user)
    db_session.commit()

    # 3 failed attempts across mixed unknown/known emails from same IP hit threshold without enumerating account existence
    details = []
    for idx in range(3):
        email = "nonexistent@example.com" if idx % 2 == 0 else user.email
        with pytest.raises(HTTPException) as bad_exc:
            _run_async(
                auth_api.login_user(
                    request=_FakeRequest(
                        json_body={"email": email, "password": "wrong-password-attempt"},
                        client_host="198.51.100.20",
                    ),
                    db=db_session,
                )
            )
        assert bad_exc.value.status_code == 401
        details.append(bad_exc.value.detail)
    assert len(set(details)) == 1

    # 4th attempt within window -> 429 Too Many Requests with Retry-After and non-enumerating message
    with pytest.raises(HTTPException) as limit_exc:
        _run_async(
            auth_api.login_user(
                request=_FakeRequest(
                    json_body={"email": user.email, "password": STRONG_DEMO_PW},
                    client_host="198.51.100.20",
                ),
                db=db_session,
            )
        )
    assert limit_exc.value.status_code == 429
    assert int(limit_exc.value.headers["Retry-After"]) >= 1
    assert "nonexistent" not in limit_exc.value.detail.lower()
    assert user.email not in limit_exc.value.detail.lower()

    # Bounded LRU eviction: adding 2 newer IPs evicts the oldest IP bucket (max_buckets=2)
    for extra_ip in ("198.51.100.21", "198.51.100.22"):
        with pytest.raises(HTTPException) as other_exc:
            _run_async(
                auth_api.login_user(
                    request=_FakeRequest(
                        json_body={"email": "other@example.com", "password": "wrong"},
                        client_host=extra_ip,
                    ),
                    db=db_session,
                )
            )
        assert other_exc.value.status_code == 401
    assert len(auth_api._login_rate_limiter._buckets) == 2
    assert "198.51.100.20" not in auth_api._login_rate_limiter._buckets

    # Advance monotonic clock past window -> new window resets limit cleanly
    clock["now"] += 61.0
    tok = _run_async(
        auth_api.login_user(
            request=_FakeRequest(
                json_body={"email": user.email, "password": STRONG_DEMO_PW},
                client_host="198.51.100.21",
            ),
            db=db_session,
        )
    )
    assert tok.access_token


def test_login_client_identity_direct_trusted_and_untrusted_proxy(monkeypatch, db_session):
    monkeypatch.setattr(auth_api.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(auth_api.settings, "SECRET_KEY", STRONG_JWT)
    monkeypatch.setattr(auth_api.settings, "ENABLE_LOGIN_RATE_LIMIT", True)
    monkeypatch.setattr(auth_api.settings, "LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(auth_api.settings, "LOGIN_RATE_LIMIT_WINDOW_SECONDS", 60)
    monkeypatch.setattr(auth_api.settings, "TRUST_X_FORWARDED_PROTO", True)
    monkeypatch.setattr(auth_api.settings, "FORWARDED_ALLOW_IPS", "127.0.0.1")

    # 1. Direct peers remain isolated
    r_direct_1 = _FakeRequest(json_body={}, client_host="192.0.2.10")
    r_direct_2 = _FakeRequest(json_body={}, client_host="192.0.2.11")
    assert auth_api._resolve_login_client_identity(r_direct_1, auth_api.settings) == "192.0.2.10"
    assert auth_api._resolve_login_client_identity(r_direct_2, auth_api.settings) == "192.0.2.11"

    # 2. Trusted reverse proxy resolves rightmost untrusted X-Forwarded-For hop
    r_trusted = _FakeRequest(
        json_body={},
        client_host="127.0.0.1",
        headers={"X-Forwarded-For": "1.1.1.1, 203.0.113.55, 127.0.0.1"},
    )
    assert auth_api._resolve_login_client_identity(r_trusted, auth_api.settings) == "203.0.113.55"

    # 3. Untrusted proxy peer sending X-Forwarded-For returns None (never trusts spoofed header,
    # and does not lock out unrelated visitors sharing that untrusted proxy IP)
    r_untrusted_a = _FakeRequest(
        json_body={"email": "a@example.com", "password": "bad"},
        client_host="10.99.0.5",
        headers={"X-Forwarded-For": "8.8.8.8"},
    )
    r_untrusted_b = _FakeRequest(
        json_body={"email": "b@example.com", "password": "bad"},
        client_host="10.99.0.5",
        headers={"X-Forwarded-For": "9.9.9.9"},
    )
    assert auth_api._resolve_login_client_identity(r_untrusted_a, auth_api.settings) is None
    for _ in range(4):
        with pytest.raises(HTTPException) as exc:
            _run_async(auth_api.login_user(request=r_untrusted_a, db=db_session))
        assert exc.value.status_code == 401
    with pytest.raises(HTTPException) as exc_b:
        _run_async(auth_api.login_user(request=r_untrusted_b, db=db_session))
    assert exc_b.value.status_code == 401


# ---------------------------------------------------------------------------
# B. Public Demo Provisioning & Validation
# ---------------------------------------------------------------------------


def test_public_demo_provisioning_disabled_by_default_creates_nothing(monkeypatch, db_session):
    _configure_prod_demo_settings(
        monkeypatch,
        enabled=False,
        demo_email=None,
        demo_password=None,
    )
    init_db_mod.init_public_demo_account(db_session)
    assert db_session.query(Organization).count() == 0
    assert db_session.query(User).count() == 0
    assert db_session.query(Role).count() == 0


@pytest.mark.parametrize(
    "email,password",
    [
        (None, STRONG_DEMO_PW),
        ("", STRONG_DEMO_PW),
        ("invalid-email-no-at", STRONG_DEMO_PW),
        ("admin@rootguard.io", STRONG_DEMO_PW),
        ("demo@example.com", None),
        ("demo@example.com", ""),
        ("demo@example.com", "password"),
        ("demo@example.com", "changeme-super-long-demo-password-999"),
        ("demo@example.com", "ShortStrong1!23"),
        ("demo@example.com", "aaaaaaaaaaaaaaaaaaaa11"),
    ],
)
def test_public_demo_validation_rejects_missing_or_weak_credentials_without_leaking(
    monkeypatch, email, password
):
    monkeypatch.delenv("DEMO_USER_EMAIL", raising=False)
    monkeypatch.delenv("DEMO_USER_PASSWORD", raising=False)
    with pytest.raises(ValueError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=STRONG_JWT,
            GOVERNANCE_HMAC_SECRET=STRONG_HMAC,
            POSTGRES_PASSWORD=STRONG_DB_PW,
            ENABLE_PUBLIC_DEMO_ACCOUNT=True,
            DEMO_USER_EMAIL=email,
            DEMO_USER_PASSWORD=password,
        )
    msg = str(exc_info.value)
    rep = repr(exc_info.value.errors())
    if password and password.strip():
        assert password not in msg
        assert password not in rep

    # Also verify runtime validate_demo_account_settings directly
    cfg = SimpleNamespace(
        ENABLE_PUBLIC_DEMO_ACCOUNT=True,
        DEMO_USER_EMAIL=email,
        DEMO_USER_PASSWORD=password,
    )
    with pytest.raises(ValueError) as direct_exc:
        validate_demo_account_settings(cfg)
    if password and password.strip():
        assert password not in str(direct_exc.value)


def test_init_public_demo_account_is_least_privilege_isolated_and_idempotent(
    monkeypatch, db_session
):
    _configure_prod_demo_settings(
        monkeypatch,
        environment="production",
        enabled=True,
        demo_email="public-demo@rootguard.example",
        demo_password=STRONG_DEMO_PW,
    )

    init_db_mod.init_public_demo_account(db_session)

    demo_org = (
        db_session.query(Organization)
        .filter(Organization.slug == "rootguard-public-demo")
        .first()
    )
    assert demo_org is not None
    assert demo_org.name == "RootGuard Public Demo"
    assert demo_org.is_demo is True

    demo_user = (
        db_session.query(User)
        .filter(User.email == "public-demo@rootguard.example")
        .first()
    )
    assert demo_user is not None
    assert demo_user.is_superuser is False
    assert demo_user.is_active is True
    assert verify_password(STRONG_DEMO_PW, demo_user.hashed_password)
    assert len(demo_user.memberships) == 1
    assert demo_user.memberships[0].organization_id == demo_org.id

    role = demo_user.memberships[0].role
    assert role.code == "demo_viewer"
    assert role.organization_id == demo_org.id
    assert {p.code for p in role.permissions} == {"org:read", "project:read", "service:read"}

    projects_before = db_session.query(Project).filter(Project.organization_id == demo_org.id).count()
    assert projects_before == 1

    # Confirm second run is idempotent AND does NOT overwrite existing password hash
    custom_hash = get_password_hash("RotatedOutsideStartup!2026#999")
    demo_user.hashed_password = custom_hash
    db_session.commit()

    init_db_mod.init_public_demo_account(db_session)

    db_session.refresh(demo_user)
    assert demo_user.hashed_password == custom_hash
    assert db_session.query(Organization).filter(Organization.slug == "rootguard-public-demo").count() == 1
    assert db_session.query(OrganizationMember).filter(OrganizationMember.user_id == demo_user.id).count() == 1
    assert db_session.query(Project).filter(Project.organization_id == demo_org.id).count() == 1


@pytest.mark.parametrize("conflict_mode", ["non_demo_org", "superuser", "ordinary_user", "elevated_role"])
def test_init_public_demo_account_fails_safely_on_conflicting_identities(
    monkeypatch, db_session, conflict_mode
):
    demo_email = "conflict-demo@rootguard.example"
    _configure_prod_demo_settings(
        monkeypatch,
        environment="production",
        enabled=True,
        demo_email=demo_email,
        demo_password=STRONG_DEMO_PW,
    )

    if conflict_mode == "non_demo_org":
        db_session.add(
            Organization(
                name="Ordinary Org",
                slug="rootguard-public-demo",
                is_demo=False,
            )
        )
    elif conflict_mode == "superuser":
        db_session.add(
            User(
                email=demo_email,
                hashed_password="hash",
                full_name="Existing Superuser",
                is_superuser=True,
            )
        )
    elif conflict_mode == "ordinary_user":
        other_org = Organization(name="Other", slug="other-org", is_demo=False)
        other_role = Role(name="Owner", code="owner")
        user = User(email=demo_email, hashed_password="hash", full_name="Ordinary User")
        db_session.add_all([other_org, other_role, user])
        db_session.flush()
        db_session.add(
            OrganizationMember(organization_id=other_org.id, user_id=user.id, role_id=other_role.id)
        )
    elif conflict_mode == "elevated_role":
        demo_org = Organization(
            name="RootGuard Public Demo",
            slug="rootguard-public-demo",
            is_demo=True,
        )
        owner_role = Role(name="Owner", code="owner")
        user = User(email=demo_email, hashed_password="hash", full_name="Elevated User")
        db_session.add_all([demo_org, owner_role, user])
        db_session.flush()
        db_session.add(
            OrganizationMember(organization_id=demo_org.id, user_id=user.id, role_id=owner_role.id)
        )
    db_session.commit()

    with pytest.raises(RuntimeError):
        init_db_mod.init_public_demo_account(db_session)


def test_dev_init_demo_user_preserved_and_blocked_in_prod(monkeypatch, db_session):
    monkeypatch.setattr(init_db_mod.settings, "ENVIRONMENT", "production")
    init_db_mod.init_demo_user(db_session)
    assert db_session.query(User).filter(User.email == "admin@rootguard.io").first() is None

    monkeypatch.setattr(init_db_mod.settings, "ENVIRONMENT", "development")
    init_db_mod.init_demo_user(db_session)
    dev_admin = db_session.query(User).filter(User.email == "admin@rootguard.io").first()
    assert dev_admin is not None
    assert dev_admin.is_superuser is True


# ---------------------------------------------------------------------------
# C & D. Tenant Isolation, Mutation Blocking, Decorator Wiring, Read Preservation
# ---------------------------------------------------------------------------


def _setup_demo_and_foreign_context(monkeypatch, db_session):
    _configure_prod_demo_settings(
        monkeypatch,
        environment="production",
        enabled=True,
        demo_email="viewer@rootguard.example",
        demo_password=STRONG_DEMO_PW,
    )
    init_db_mod.init_public_demo_account(db_session)

    demo_org = (
        db_session.query(Organization)
        .filter(Organization.slug == "rootguard-public-demo")
        .first()
    )
    demo_user = (
        db_session.query(User)
        .filter(User.email == "viewer@rootguard.example")
        .first()
    )
    demo_proj = db_session.query(Project).filter(Project.organization_id == demo_org.id).first()
    demo_env = db_session.query(Environment).filter(Environment.project_id == demo_proj.id).first()
    demo_svc = db_session.query(Service).filter(Service.environment_id == demo_env.id).first()
    demo_svc2 = (
        db_session.query(Service)
        .filter(Service.environment_id == demo_env.id, Service.id != demo_svc.id)
        .first()
    )
    demo_flow = db_session.query(BusinessFlow).filter(BusinessFlow.environment_id == demo_env.id).first()
    demo_src = db_session.query(TelemetrySource).filter(TelemetrySource.organization_id == demo_org.id).first()
    demo_slo = db_session.query(SLODefinitionRecord).filter(SLODefinitionRecord.organization_id == demo_org.id).first()
    demo_inc = db_session.query(IncidentRecord).filter(IncidentRecord.organization_id == demo_org.id).first()
    demo_gov = (
        db_session.query(GovernanceApprovalRequest)
        .filter(GovernanceApprovalRequest.organization_id == demo_org.id)
        .first()
    )
    demo_gov_pending = GovernanceApprovalRequest(
        id=f"REQ-PEND-{uuid.uuid4().hex[:6].upper()}",
        organization_id=demo_org.id,
        incident_id=demo_inc.id,
        service_name=demo_svc.name,
        remediation_plan_id="PLAN-PEND",
        action_title="Pending Demo Approval",
        risk_level="LOW",
        sign_off_level="TEAM_LEAD",
        status="PENDING",
    )
    demo_exec_failed = RemediationExecutionRecord(
        id=f"REM-FAIL-{uuid.uuid4().hex[:6].upper()}",
        organization_id=demo_org.id,
        incident_id=demo_inc.id,
        remediation_plan_id="PLAN-FAIL",
        governance_request_id=demo_gov.id,
        status="FAILED",
        current_step=0,
        total_steps=1,
        step_details=[],
    )
    demo_policy = ReliabilityPolicyRecord(
        id=f"POL-DEMO-{uuid.uuid4().hex[:6].upper()}",
        organization_id=demo_org.id,
        slo_id=demo_slo.id,
        policy_name="Demo Policy",
        trigger_budget_status="BREACHING",
        action_type="FREEZE_DEPLOYMENTS",
        status="PROPOSED",
    )
    demo_guardrail = PreventiveGuardrailRecord(
        id=f"GR-DEMO-{uuid.uuid4().hex[:6].upper()}",
        organization_id=demo_org.id,
        source_incident_id=demo_inc.id,
        service_id=str(demo_svc.id),
        rule_signature="sig-demo",
        guardrail_name="Demo Guardrail",
        metric_name="latency_ms",
        comparison_operator=">",
        threshold_value=500.0,
        rationale="Demo rationale",
        expected_prevention_benefit="Prevent outage",
        confidence_score=0.9,
        risk_level="LOW",
        status="PROPOSED",
    )
    demo_eval = ErrorBudgetEvaluationRecord(
        id=f"EVAL-DEMO-{uuid.uuid4().hex[:6].upper()}",
        organization_id=demo_org.id,
        slo_id=demo_slo.id,
        total_events_measured=100,
        bad_events_measured=3,
        allowed_failure_rate=0.01,
        observed_failure_rate=0.03,
        remaining_budget_percentage=0.0,
        burn_rate_short_window=3.0,
        burn_rate_long_window=3.0,
        effective_burn_rate=3.0,
        previous_budget_status=None,
        budget_status="AT_RISK",
    )
    db_session.add_all(
        [demo_gov_pending, demo_exec_failed, demo_policy, demo_guardrail, demo_eval]
    )
    db_session.commit()

    AuditChainService.create_audit_entry(
        db=db_session,
        organization_id=demo_org.id,
        event_type="DEMO_SEEDED",
        description="Initial read-only demo audit entry",
        actor="system@rootguard.io",
        incident_id=demo_inc.id,
    )

    foreign = _seed_foreign_tenant(db_session)
    db_session.refresh(demo_user)

    return {
        "org": demo_org,
        "user": demo_user,
        "project": demo_proj,
        "env": demo_env,
        "service": demo_svc,
        "service2": demo_svc2,
        "flow": demo_flow,
        "source": demo_src,
        "slo": demo_slo,
        "incident": demo_inc,
        "gov_pending": demo_gov_pending,
        "exec_failed": demo_exec_failed,
        "policy": demo_policy,
        "guardrail": demo_guardrail,
        "eval": demo_eval,
        "foreign": foreign,
    }


def _assert_403(callable_fn):
    with pytest.raises(HTTPException) as exc_info:
        callable_fn()
    assert exc_info.value.status_code == 403


def test_demo_viewer_blocked_403_across_all_mutation_endpoints_and_api_keys(
    monkeypatch, db_session
):
    ctx = _setup_demo_and_foreign_context(monkeypatch, db_session)
    demo_user = ctx["user"]
    demo_org = ctx["org"]
    foreign = ctx["foreign"]

    # 1. Organization creation + API-key listing + unauthorized foreign API-key lookup
    _assert_403(
        lambda: organizations_api.create_organization(
            org_in=OrganizationCreate(name="Sprawl Org"),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: api_keys_api.list_api_keys(
            org_id=demo_org.id,
            current_user=demo_user,
            db=db_session,
        )
    )
    with pytest.raises(HTTPException) as api_key_exc:
        get_api_key_context(api_key_header=None, db=db_session)
    assert api_key_exc.value.status_code == 401

    # 2. Projects, Environments, Services, Service Connections, Business Flows
    _assert_403(
        lambda: projects_api.create_project(
            project_in=ProjectCreate(organization_id=demo_org.id, name="New Proj"),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: projects_api.update_project(
            project_id=ctx["project"].id,
            project_in=ProjectUpdate(name="Renamed"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: projects_api.delete_project(
            project_id=ctx["project"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: environments_api.create_environment(
            env_in=EnvironmentCreate(project_id=ctx["project"].id, name="qa"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: environments_api.update_environment(
            env_id=ctx["env"].id,
            env_in=EnvironmentUpdate(name="hacked-env"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: environments_api.delete_environment(
            env_id=ctx["env"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: services_api.create_service(
            service_in=ServiceCreate(environment_id=ctx["env"].id, name="evil-svc"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: service_connections_api.create_service_connection(
            conn_in=ServiceConnectionCreate(
                business_flow_id=ctx["flow"].id,
                source_service_id=ctx["service"].id,
                target_service_id=ctx["service2"].id,
            ),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: business_flows_api.create_business_flow(
            flow_in=BusinessFlowCreate(environment_id=ctx["env"].id, name="new-flow"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: business_flows_api.update_business_flow(
            flow_id=ctx["flow"].id,
            flow_in=BusinessFlowUpdate(name="hacked-flow"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: business_flows_api.delete_business_flow(
            flow_id=ctx["flow"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )

    # 3. SLO & Reliability Policy mutations
    _assert_403(
        lambda: slo_api.create_slo(
            req=SLODefinitionCreate(slo_name="Evil SLO", slo_type="AVAILABILITY"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: slo_api.submit_policy_decision(
            policy_id=ctx["policy"].id,
            req=ReliabilityPolicyDecisionRequest(decision="APPROVE"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )

    # 4. Telemetry ingestion, webhook, sources, and verification mutations
    _assert_403(
        lambda: _run_async(
            telemetry_api.ingest_telemetry_event(
                req=TelemetryIngestRequest(
                    source_id=ctx["source"].id,
                    organization_id=demo_org.id,
                    service_id=ctx["service"].id,
                    business_flow_id=ctx["flow"].id,
                    latency_ms=2500.0,
                    status_code=500,
                    error_count=10,
                ),
                current_user=demo_user,
                db=db_session,
                x_request_id=None,
            )
        )
    )
    _assert_403(
        lambda: _run_async(
            webhook_api.ingest_generic_webhook(
                payload=webhook_api.GenericWebhookPayload(
                    organization_id=demo_org.id,
                    service="payment-gateway",
                    level="ERROR",
                    status_code=500,
                ),
                organization_id=None,
                current_user=demo_user,
                db=db_session,
            )
        )
    )
    _assert_403(
        lambda: telemetry_api.create_telemetry_source(
            source_in=TelemetrySourceCreate(
                organization_id=demo_org.id, name="rogue-source"
            ),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: telemetry_api.update_telemetry_source(
            source_id=ctx["source"].id,
            source_in=TelemetrySourceUpdate(is_active=False),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: telemetry_api.delete_telemetry_source(
            source_id=ctx["source"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: telemetry_api.verify_business_flow_mapper(
            req=BusinessFlowMappingRequest(service_id=ctx["service"].id),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: telemetry_api.verify_service_health_engine(
            req=ServiceHealthVerifyRequest(service_id=ctx["service"].id, reset_window=True),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: telemetry_api.verify_impact_analyzer(
            req=ImpactVerifyRequest(service_id=ctx["service"].id, reset_window=True),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: telemetry_api.verify_business_risk_engine(
            req=RiskVerifyRequest(service_id=ctx["service"].id, reset_window=True),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )

    # 5. Incident, Post-Mortem, Guardrails, AI, Governance, Remediation, Demo Seed
    _assert_403(
        lambda: incidents_api.verify_incident_generator(
            req=IncidentGeneratorVerifyRequest(service_id=ctx["service"].id),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: incidents_api.update_incident_status(
            incident_id=ctx["incident"].id,
            req=incidents_api.IncidentStatusPatchRequest(status="OPEN"),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: incidents_api.update_incident_severity(
            incident_id=ctx["incident"].id,
            req=incidents_api.IncidentSeverityPatchRequest(severity="CRITICAL"),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: post_mortem_api.generate_post_mortem_report(
            incident_id=ctx["incident"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: post_mortem_api.submit_guardrail_decision(
            guardrail_id=ctx["guardrail"].id,
            req=GuardrailDecisionRequest(decision="APPROVE"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: post_mortem_api.activate_guardrail(
            guardrail_id=ctx["guardrail"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: post_mortem_api.deactivate_guardrail(
            guardrail_id=ctx["guardrail"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: ai_api.verify_context_builder(
            req=ContextVerifyRequest(service_id=ctx["service"].id),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: ai_api.analyze_incident_root_cause(
            req=ai_api.AnalyzeReasoningRequest(
                incident_id=ctx["incident"].id, service_name=ctx["service"].name
            ),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: ai_api.generate_remediation_plan_api(
            req=ai_api.RemediationPlanRequest(
                incident_id=ctx["incident"].id, service_name=ctx["service"].name
            ),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: _run_async(
            governance_api.submit_governance_decision(
                request_id=ctx["gov_pending"].id,
                req=GovernanceDecisionRequest(
                    decision="APPROVE", reviewer="demo", justification="attempt"
                ),
                current_user=demo_user,
                db=db_session,
            )
        )
    )
    _assert_403(
        lambda: _run_async(
            remediation_api.retry_remediation_execution(
                execution_id=ctx["exec_failed"].id,
                req=RemediationRetryRequest(reason="attempt retry"),
                current_user=demo_user,
                db=db_session,
            )
        )
    )
    _assert_403(
        lambda: demo_api.seed_demo_environment(
            organization_id=demo_org.id,
            db=db_session,
            current_user=demo_user,
            x_demo_mode="true",
        )
    )
    # Even if ENVIRONMENT were switched to development, demo_viewer still lacks org:write for /demo/seed
    monkeypatch.setattr(demo_api.settings, "ENVIRONMENT", "development")
    _assert_403(
        lambda: demo_api.seed_demo_environment(
            organization_id=demo_org.id,
            db=db_session,
            current_user=demo_user,
            x_demo_mode="true",
        )
    )

    # Foreign-tenant write rejection check
    _assert_403(
        lambda: projects_api.create_project(
            project_in=ProjectCreate(organization_id=foreign["org"].id, name="Cross Tenant"),
            current_user=demo_user,
            db=db_session,
        )
    )


def test_decorator_wired_routes_enforce_require_permission_against_demo_viewer(
    monkeypatch, db_session
):
    ctx = _setup_demo_and_foreign_context(monkeypatch, db_session)
    demo_user = ctx["user"]
    demo_org = ctx["org"]

    expected_routes = {
        ("PUT", "/api/v1/organizations/{org_id}"): "org:write",
        ("DELETE", "/api/v1/organizations/{org_id}"): "org:write",
        ("POST", "/api/v1/organizations/{org_id}/invite"): "org:write",
        ("POST", "/api/v1/organizations/{org_id}/api-keys"): "organization:write",
        ("DELETE", "/api/v1/organizations/{org_id}/api-keys/{key_id}"): "organization:write",
    }

    matched = {}
    for route in app_main.app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in route.methods:
            key = (method, route.path)
            if key in expected_routes:
                perms = [
                    dep.call
                    for dep in route.dependant.dependencies
                    if isinstance(dep.call, RequirePermission)
                ]
                matched[key] = perms

    assert set(matched.keys()) == set(expected_routes.keys())
    for key, required_code in expected_routes.items():
        perms = matched[key]
        assert any(p.required_permission == required_code for p in perms)
        for perm_dep in perms:
            _assert_403(
                lambda pd=perm_dep: pd(
                    organization_id=demo_org.id,
                    current_user=demo_user,
                    db=db_session,
                )
            )


def test_demo_viewer_cannot_access_foreign_tenant_resources(monkeypatch, db_session):
    ctx = _setup_demo_and_foreign_context(monkeypatch, db_session)
    demo_user = ctx["user"]
    foreign = ctx["foreign"]

    _assert_403(
        lambda: resolve_authorized_organization_id(foreign["org"].id, demo_user, db_session)
    )
    _assert_403(
        lambda: projects_api.list_projects(
            organization_id=foreign["org"].id, current_user=demo_user, db=db_session
        )
    )
    _assert_403(
        lambda: telemetry_api.list_telemetry_sources(
            organization_id=foreign["org"].id, current_user=demo_user, db=db_session
        )
    )
    _assert_403(
        lambda: slo_api.list_slos(
            organization_id=foreign["org"].id, current_user=demo_user, db=db_session
        )
    )

    for fn in (
        lambda: projects_api.get_project_by_id(
            project_id=foreign["project"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        ),
        lambda: environments_api.get_environment(
            env_id=foreign["env"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        ),
        lambda: business_flows_api.get_business_flow(
            flow_id=foreign["flow"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        ),
        lambda: incidents_api.get_incident_by_id(
            incident_id=foreign["incident"].id,
            current_user=demo_user,
            db=db_session,
        ),
        lambda: slo_api.get_slo(
            slo_id=foreign["slo"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        ),
        lambda: remediation_api.get_remediation_execution_by_id(
            execution_id=foreign["execution"].id,
            current_user=demo_user,
            db=db_session,
        ),
    ):
        with pytest.raises(HTTPException) as exc_info:
            fn()
        assert exc_info.value.status_code == 404


def test_demo_viewer_read_endpoints_and_audit_verification_preserve_state(
    monkeypatch, db_session
):
    ctx = _setup_demo_and_foreign_context(monkeypatch, db_session)
    demo_user = ctx["user"]
    demo_org = ctx["org"]

    eval_calls = []
    policy_calls = []
    monkeypatch.setattr(
        SloEngineService,
        "evaluate_slo",
        staticmethod(lambda *a, **kw: eval_calls.append((a, kw))),
    )
    monkeypatch.setattr(
        ReliabilityPolicyEngine,
        "evaluate_policy_triggers",
        staticmethod(lambda *a, **kw: policy_calls.append((a, kw))),
    )

    eval_count_before = (
        db_session.query(ErrorBudgetEvaluationRecord)
        .filter(ErrorBudgetEvaluationRecord.organization_id == demo_org.id)
        .count()
    )
    audit_count_before = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == demo_org.id)
        .count()
    )

    profile = users_api.get_current_user_profile(current_user=demo_user, db=db_session)
    assert profile.email == demo_user.email

    orgs = organizations_api.list_user_organizations(current_user=demo_user, db=db_session)
    assert [o.id for o in orgs] == [demo_org.id]
    assert RequirePermission("org:read")(organization_id=demo_org.id, current_user=demo_user, db=db_session) is True
    org_detail = organizations_api.get_organization_by_id(
        org_id=demo_org.id, current_user=demo_user, db=db_session
    )
    assert org_detail.id == demo_org.id

    projects = projects_api.list_projects(
        organization_id=demo_org.id, current_user=demo_user, db=db_session
    )
    assert len(projects) == 1
    assert projects_api.get_project_by_id(
        project_id=ctx["project"].id,
        organization_id=None,
        current_user=demo_user,
        db=db_session,
    ).id == ctx["project"].id

    envs = environments_api.list_environments(
        project_id=ctx["project"].id,
        organization_id=None,
        current_user=demo_user,
        db=db_session,
    )
    assert len(envs) == 1
    assert environments_api.get_environment(
        env_id=ctx["env"].id,
        organization_id=None,
        current_user=demo_user,
        db=db_session,
    ).id == ctx["env"].id

    svcs = services_api.list_services(
        environment_id=ctx["env"].id,
        organization_id=None,
        current_user=demo_user,
        db=db_session,
    )
    assert len(svcs) >= 2
    conns = service_connections_api.list_service_connections(
        business_flow_id=ctx["flow"].id,
        organization_id=None,
        current_user=demo_user,
        db=db_session,
    )
    assert len(conns) == 2

    flows = business_flows_api.list_business_flows(
        environment_id=ctx["env"].id,
        organization_id=None,
        current_user=demo_user,
        db=db_session,
    )
    assert len(flows) == 1
    assert business_flows_api.get_business_flow(
        flow_id=ctx["flow"].id,
        organization_id=None,
        current_user=demo_user,
        db=db_session,
    ).id == ctx["flow"].id

    topo = topology_api.get_topology_map(
        environment_id=None,
        organization_id=demo_org.id,
        current_user=demo_user,
        db=db_session,
    )
    assert len(topo.nodes) >= 2

    assert len(
        telemetry_api.list_telemetry_events(
            organization_id=None,
            source_id=None,
            event_type=None,
            service_id=None,
            business_flow_id=None,
            limit=100,
            current_user=demo_user,
            db=db_session,
        )
    ) == 1
    assert len(
        telemetry_api.list_telemetry_sources(
            organization_id=None, current_user=demo_user, db=db_session
        )
    ) == 1
    assert (
        telemetry_api.get_telemetry_stats(
            organization_id=None, current_user=demo_user, db=db_session
        ).validated_events
        == 1
    )
    assert len(
        telemetry_api.get_live_service_health(
            organization_id=None, current_user=demo_user, db=db_session
        )
    ) >= 2

    incidents = incidents_api.list_incidents(
        status_filter=None,
        severity_filter=None,
        service_id=None,
        organization_id=None,
        current_user=demo_user,
        db=db_session,
    )
    assert [i["id"] for i in incidents] == [ctx["incident"].id]
    assert (
        incidents_api.get_incident_by_id(
            incident_id=ctx["incident"].id, current_user=demo_user, db=db_session
        )["id"]
        == ctx["incident"].id
    )

    slos = slo_api.list_slos(
        organization_id=None, current_user=demo_user, db=db_session
    )
    assert [s.id for s in slos] == [ctx["slo"].id]
    assert (
        slo_api.get_slo(
            slo_id=ctx["slo"].id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        ).id
        == ctx["slo"].id
    )
    evals = slo_api.get_slo_evaluations(
        slo_id=ctx["slo"].id,
        organization_id=None,
        current_user=demo_user,
        db=db_session,
    )
    assert [e.id for e in evals] == [ctx["eval"].id]
    assert len(eval_calls) == 0
    assert len(policy_calls) == 0
    assert (
        db_session.query(ErrorBudgetEvaluationRecord)
        .filter(ErrorBudgetEvaluationRecord.organization_id == demo_org.id)
        .count()
        == eval_count_before
    )

    assert len(
        slo_api.list_reliability_policies(
            organization_id=None, current_user=demo_user, db=db_session
        )
    ) == 1

    gov_reqs = governance_api.list_approval_requests(
        current_user=demo_user, db=db_session
    )
    assert len(gov_reqs) == 2

    audit_events = governance_api.list_audit_events(
        current_user=demo_user, db=db_session
    )
    assert len(audit_events) == audit_count_before

    audit_verify = governance_api.verify_audit_logs(
        current_user=demo_user, db=db_session
    )
    assert audit_verify.chain_valid is True
    assert audit_verify.verified_count == audit_count_before
    assert (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == demo_org.id)
        .count()
        == audit_count_before
    )

    execs = remediation_api.list_remediation_executions(
        current_user=demo_user, db=db_session
    )
    assert len(execs) == 2
    assert (
        remediation_api.get_remediation_execution_by_id(
            execution_id=ctx["exec_failed"].id,
            current_user=demo_user,
            db=db_session,
        ).id
        == ctx["exec_failed"].id
    )
    assert (
        remediation_api.get_remediation_execution_state_by_incident(
            incident_id=ctx["incident"].id,
            current_user=demo_user,
            db=db_session,
        ).incident_id
        == ctx["incident"].id
    )

    overview = intelligence_api.get_intelligence_overview(
        current_user=demo_user, db=db_session
    )
    assert overview.organization_id == str(demo_org.id)
    assert isinstance(
        intelligence_api.list_correlations(current_user=demo_user, db=db_session),
        list,
    )
    assert intelligence_api.evaluate_blast_radius(
        current_user=demo_user, db=db_session
    ) is not None

    assert isinstance(
        post_mortem_api.list_post_mortems(
            organization_id=None, current_user=demo_user, db=db_session
        ),
        list,
    )
    assert len(
        post_mortem_api.list_preventive_guardrails(
            status_filter=None,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    ) == 1


# ---------------------------------------------------------------------------
# E. Production Safeguards
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env", ["production", "staging"])
def test_production_seed_stays_403_even_when_public_demo_enabled(
    monkeypatch, db_session, env
):
    _configure_prod_demo_settings(
        monkeypatch,
        environment=env,
        enabled=True,
        demo_email="prod-demo@rootguard.example",
        demo_password=STRONG_DEMO_PW,
    )
    init_db_mod.init_public_demo_account(db_session)

    demo_user = (
        db_session.query(User)
        .filter(User.email == "prod-demo@rootguard.example")
        .first()
    )
    superuser = User(
        email="su@rootguard.example",
        hashed_password="hash",
        full_name="SU",
        is_active=True,
        is_superuser=True,
    )
    db_session.add(superuser)
    db_session.commit()

    for caller in (demo_user, superuser):
        _assert_403(
            lambda c=caller: demo_api.seed_demo_environment(
                organization_id=None,
                db=db_session,
                current_user=c,
                x_demo_mode="true",
            )
        )


# ---------------------------------------------------------------------------
# F. Stage 0.6D.10 Remediation Regressions (Intelligence & /ready)
# ---------------------------------------------------------------------------


def test_intelligence_overview_and_correlations_are_strictly_read_only_for_demo_viewer(
    monkeypatch, db_session
):
    ctx = _setup_demo_and_foreign_context(monkeypatch, db_session)
    demo_org = ctx["org"]
    demo_user = ctx["user"]
    foreign_org = ctx["foreign"]["org"]

    # Configure breaching SLO + active guardrail so mutating correlation/overview paths would write rows
    breaching_eval = ErrorBudgetEvaluationRecord(
        id=f"EVAL-BREACH-{uuid.uuid4().hex[:6].upper()}",
        organization_id=demo_org.id,
        slo_id=ctx["slo"].id,
        total_events_measured=100,
        bad_events_measured=20,
        allowed_failure_rate=0.01,
        observed_failure_rate=0.20,
        remaining_budget_percentage=0.0,
        burn_rate_short_window=20.0,
        burn_rate_long_window=20.0,
        effective_burn_rate=20.0,
        previous_budget_status="AT_RISK",
        budget_status="BREACHING",
        evaluated_at=(ctx["eval"].evaluated_at or datetime.now(timezone.utc))
        + timedelta(seconds=10),
    )
    ctx["guardrail"].status = "ACTIVE"
    ctx["incident"].status = "OPEN"
    existing_demo_corr = CrossDomainCorrelationRecord(
        id=f"CDC-DEMO-{uuid.uuid4().hex[:6].upper()}",
        organization_id=demo_org.id,
        slo_id=ctx["slo"].id,
        incident_id=ctx["incident"].id,
        correlation_type="SLO_INCIDENT_LINK",
        confidence_score=0.95,
    )
    existing_foreign_corr = CrossDomainCorrelationRecord(
        id=f"CDC-FOR-{uuid.uuid4().hex[:6].upper()}",
        organization_id=foreign_org.id,
        slo_id=ctx["foreign"]["slo"].id,
        incident_id=ctx["foreign"]["incident"].id,
        correlation_type="SLO_INCIDENT_LINK",
        confidence_score=0.95,
    )
    db_session.add_all([breaching_eval, existing_demo_corr, existing_foreign_corr])
    db_session.commit()

    snap_before = db_session.query(ReliabilityScoreSnapshotRecord).count()
    audit_before = db_session.query(GovernanceAuditLog).count()
    corr_before = db_session.query(CrossDomainCorrelationRecord).count()

    # Spy on mutating service methods, audit writes, and SSE event publishing
    write_calls = []
    sse_calls = []
    orig_calc = IntelligenceCorrelationService.calculate_composite_reliability_score
    orig_detect = IntelligenceCorrelationService.detect_cross_domain_correlations
    orig_audit = AuditChainService.create_audit_entry
    orig_publish = DistributedEventBroker.publish_event

    def _spy_calc(db, organization_id):
        write_calls.append(("calc", organization_id))
        return orig_calc(db=db, organization_id=organization_id)

    def _spy_detect(db, organization_id):
        write_calls.append(("detect", organization_id))
        return orig_detect(db=db, organization_id=organization_id)

    def _spy_audit(*args, **kwargs):
        write_calls.append(("audit", kwargs.get("event_type")))
        return orig_audit(*args, **kwargs)

    async def _spy_publish(self, envelope):
        sse_calls.append(envelope.eventType)
        return await orig_publish(self, envelope)

    monkeypatch.setattr(
        IntelligenceCorrelationService, "calculate_composite_reliability_score", staticmethod(_spy_calc)
    )
    monkeypatch.setattr(
        IntelligenceCorrelationService, "detect_cross_domain_correlations", staticmethod(_spy_detect)
    )
    monkeypatch.setattr(AuditChainService, "create_audit_entry", staticmethod(_spy_audit))
    monkeypatch.setattr(DistributedEventBroker, "publish_event", _spy_publish)

    # 1. Demo viewer with no prior snapshot: computes accurate in-memory overview with zero writes
    overview = intelligence_api.get_intelligence_overview(current_user=demo_user, db=db_session)
    assert overview.organization_id == str(demo_org.id)
    assert overview.breaching_slo_count == 1
    assert overview.active_incident_count == 1
    assert overview.active_guardrail_count == 1
    assert overview.pending_governance_count == 1
    assert 0.0 <= overview.composite_score <= 100.0

    # 2. Demo viewer correlations: returns persisted tenant row only, creates zero new rows
    corrs = intelligence_api.list_correlations(current_user=demo_user, db=db_session)
    assert [c.id for c in corrs] == [existing_demo_corr.id]
    assert all(c.organization_id == str(demo_org.id) for c in corrs)

    assert write_calls == []
    assert sse_calls == []
    assert db_session.query(ReliabilityScoreSnapshotRecord).count() == snap_before
    assert db_session.query(GovernanceAuditLog).count() == audit_before
    assert db_session.query(CrossDomainCorrelationRecord).count() == corr_before

    # 3. Authorized non-demo user preserves existing mutating behaviour (persists snapshot, audit & guardrail correlation)
    admin_user = User(
        email=f"intel-admin-{uuid.uuid4().hex[:6]}@rootguard.example",
        hashed_password="hash",
        full_name="Intel Admin",
        is_active=True,
        is_superuser=False,
    )
    admin_role = Role(name="Owner", code="owner", organization_id=demo_org.id)
    db_session.add_all([admin_user, admin_role])
    db_session.flush()
    db_session.add(
        OrganizationMember(
            organization_id=demo_org.id, user_id=admin_user.id, role_id=admin_role.id
        )
    )
    db_session.commit()
    db_session.refresh(admin_user)

    admin_overview = intelligence_api.get_intelligence_overview(
        current_user=admin_user, db=db_session
    )
    admin_corrs = intelligence_api.list_correlations(current_user=admin_user, db=db_session)

    assert admin_overview.organization_id == str(demo_org.id)
    assert db_session.query(ReliabilityScoreSnapshotRecord).count() == snap_before + 1
    assert db_session.query(GovernanceAuditLog).count() == audit_before + 1
    assert db_session.query(CrossDomainCorrelationRecord).count() == corr_before + 1
    assert len(admin_corrs) == 2

    # 4. Demo viewer subsequently sees persisted snapshot without creating additional rows
    write_calls.clear()
    snap_after_admin = db_session.query(ReliabilityScoreSnapshotRecord).count()
    audit_after_admin = db_session.query(GovernanceAuditLog).count()
    demo_overview_persisted = intelligence_api.get_intelligence_overview(
        current_user=demo_user, db=db_session
    )
    assert demo_overview_persisted.composite_score == admin_overview.composite_score
    assert write_calls == []
    assert db_session.query(ReliabilityScoreSnapshotRecord).count() == snap_after_admin
    assert db_session.query(GovernanceAuditLog).count() == audit_after_admin


def test_evaluate_blast_radius_scoped_to_authorized_organization(monkeypatch, db_session):
    ctx = _setup_demo_and_foreign_context(monkeypatch, db_session)
    demo_org = ctx["org"]
    demo_user = ctx["user"]
    foreign = ctx["foreign"]

    # Seeded demo topology already connects payment-gateway (ctx["service"]) -> auth-service -> db-cluster.
    # Mark demo incident OPEN so blast radius evaluates active incident topology.
    ctx["incident"].status = "OPEN"
    # Add cross-tenant edges on foreign flow, including one referencing demo service ID as source:
    foreign_edge_colliding_source = ServiceConnection(
        business_flow_id=foreign["flow"].id,
        source_service_id=ctx["service"].id,
        target_service_id=foreign["service2"].id,
        connection_type="HTTP",
    )
    foreign_edge_own = ServiceConnection(
        business_flow_id=foreign["flow"].id,
        source_service_id=foreign["service"].id,
        target_service_id=foreign["service2"].id,
        connection_type="HTTP",
    )
    db_session.add_all([foreign_edge_colliding_source, foreign_edge_own])
    db_session.commit()

    demo_blast = intelligence_api.evaluate_blast_radius(
        current_user=demo_user, db=db_session
    )
    assert demo_blast.organization_id == str(demo_org.id)
    assert ctx["service"].name in demo_blast.affected_services
    assert demo_blast.direct_downstream_count == 1
    assert demo_blast.indirect_downstream_count == 1
    assert demo_blast.blast_radius_index == 1.5

    # Foreign tenant sees only its own topology edge
    foreign_blast = IntelligenceCorrelationService.evaluate_blast_radius(
        db=db_session, organization_id=foreign["org"].id
    )
    assert foreign_blast.organization_id == str(foreign["org"].id)
    assert foreign_blast.direct_downstream_count == 1
    assert foreign_blast.indirect_downstream_count == 0
    assert foreign_blast.blast_radius_index == 1.0


def test_ready_endpoint_masks_raw_database_exception_details(db_session, caplog):
    healthy = app_main.basic_readiness_check(db=db_session)
    assert healthy["status"] == "ready"
    assert healthy["database"] == "connected"

    class _FailingDB:
        def execute(self, *_args, **_kwargs):
            raise RuntimeError(
                "postgresql+psycopg2://secret_ci_user:SuperSecretDbPass!123@db.internal:5432/prod_db connection refused"
            )

    with caplog.at_level(logging.WARNING, logger="app.main"):
        with pytest.raises(HTTPException) as exc_info:
            app_main.basic_readiness_check(db=_FailingDB())

    assert exc_info.value.status_code == 503
    assert exc_info.value.detail == "Database connection unavailable."
    for sensitive in (
        "SuperSecretDbPass!123",
        "secret_ci_user",
        "db.internal",
        "connection refused",
        "RuntimeError",
        "postgresql",
    ):
        assert sensitive not in exc_info.value.detail

    assert "Database readiness check failed" in caplog.text
    assert "RuntimeError" in caplog.text
    for rec in caplog.records:
        assert rec.exc_info is None
        assert rec.exc_text is None
    for sensitive in (
        "SuperSecretDbPass!123",
        "secret_ci_user",
        "db.internal",
        "connection refused",
        "postgresql",
    ):
        assert sensitive not in caplog.text


# ---------------------------------------------------------------------------
# F. Hardened Demo Role Scope, Permission Cleanup, and Cross-Org Role Checks
# ---------------------------------------------------------------------------


def test_init_public_demo_account_fails_closed_for_cross_org_or_spoofed_demo_role(
    monkeypatch, db_session
):
    demo_email = "demo-viewer@rootguard.example"
    _configure_prod_demo_settings(
        monkeypatch,
        environment="production",
        enabled=True,
        demo_email=demo_email,
        demo_password=STRONG_DEMO_PW,
    )

    # Case 1: existing demo user assigned a "demo_viewer" role owned by another org
    demo_org = Organization(
        name="RootGuard Public Demo",
        slug="rootguard-public-demo",
        is_demo=True,
    )
    other_org = Organization(
        name="Foreign Role Org",
        slug=f"foreign-role-org-{uuid.uuid4().hex[:6]}",
        is_demo=False,
    )
    db_session.add_all([demo_org, other_org])
    db_session.flush()

    foreign_demo_role = Role(
        name="Demo Viewer",
        code="demo_viewer",
        organization_id=other_org.id,
        is_system_role=False,
    )
    original_pw_hash = get_password_hash("KeepExistingPassword!123")
    demo_user = User(
        email=demo_email,
        hashed_password=original_pw_hash,
        full_name="Existing Demo User",
        is_active=True,
        is_superuser=False,
    )
    db_session.add_all([foreign_demo_role, demo_user])
    db_session.flush()
    db_session.add(
        OrganizationMember(
            organization_id=demo_org.id,
            user_id=demo_user.id,
            role_id=foreign_demo_role.id,
        )
    )
    db_session.commit()

    assert has_demo_viewer_restriction(demo_user, db_session) is True
    with pytest.raises(RuntimeError):
        init_db_mod.init_public_demo_account(db_session)

    db_session.refresh(demo_user)
    assert demo_user.hashed_password == original_pw_hash

    # Case 2: separate role in demo_org matching code case-insensitively with extra write perm
    db_session.query(OrganizationMember).delete()
    db_session.query(Role).delete()
    db_session.flush()

    write_perm = Permission(code="org:write", name="Organization Write")
    spoofed_role = Role(
        name="Spoofed Demo Viewer",
        code="DEMO_VIEWER",
        organization_id=demo_org.id,
        is_system_role=False,
    )
    spoofed_role.permissions = [write_perm]
    db_session.add_all([write_perm, spoofed_role])
    db_session.flush()
    db_session.add(
        OrganizationMember(
            organization_id=demo_org.id,
            user_id=demo_user.id,
            role_id=spoofed_role.id,
        )
    )
    db_session.commit()

    assert has_demo_viewer_restriction(demo_user, db_session) is True
    with pytest.raises(RuntimeError):
        init_db_mod.init_public_demo_account(db_session)
    db_session.refresh(demo_user)
    assert demo_user.hashed_password == original_pw_hash


def test_init_public_demo_strips_unexpected_role_permissions_and_preserves_password(
    monkeypatch, db_session
):
    demo_email = "viewer@rootguard.example"
    _configure_prod_demo_settings(
        monkeypatch,
        environment="production",
        enabled=True,
        demo_email=demo_email,
        demo_password=STRONG_DEMO_PW,
    )
    init_db_mod.init_public_demo_account(db_session)

    demo_org = (
        db_session.query(Organization)
        .filter(Organization.slug == "rootguard-public-demo")
        .one()
    )
    demo_user = db_session.query(User).filter(User.email == demo_email).one()
    membership = (
        db_session.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == demo_org.id,
            OrganizationMember.user_id == demo_user.id,
        )
        .one()
    )
    demo_role = db_session.query(Role).filter(Role.id == membership.role_id).one()
    original_pw_hash = demo_user.hashed_password

    # Attach an unexpected write permission directly to the demo role.
    org_write = Permission(code="org:write", name="Organization Write")
    inc_write = Permission(code="incident:write", name="Incident Write")
    db_session.add_all([org_write, inc_write])
    db_session.flush()
    demo_role.permissions.extend([org_write, inc_write])
    db_session.commit()

    # Re-run initializer with a different configured password to verify idempotency & preservation.
    monkeypatch.setattr(
        init_db_mod.settings,
        "DEMO_USER_PASSWORD",
        "DifferentStrongDemoPw!2026#Rotate",
    )
    init_db_mod.init_public_demo_account(db_session)

    db_session.refresh(demo_user)
    db_session.refresh(demo_role)
    assert demo_user.hashed_password == original_pw_hash
    assert demo_role.organization_id == demo_org.id
    assert {perm.code for perm in demo_role.permissions} == {
        "org:read",
        "project:read",
        "service:read",
    }
    assert has_demo_viewer_restriction(demo_user, db_session) is True

    _assert_403(
        lambda: projects_api.create_project(
            project_in=ProjectCreate(organization_id=demo_org.id, name="Blocked"),
            current_user=demo_user,
            db=db_session,
        )
    )


def test_demo_viewer_exact_permissions_and_representative_domain_writes_denied(
    monkeypatch, db_session
):
    ctx = _setup_demo_and_foreign_context(monkeypatch, db_session)
    demo_user = ctx["user"]
    demo_org = ctx["org"]

    membership = (
        db_session.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == demo_org.id,
            OrganizationMember.user_id == demo_user.id,
        )
        .one()
    )
    demo_role = db_session.query(Role).filter(Role.id == membership.role_id).one()

    assert demo_role.organization_id == demo_org.id
    assert demo_role.code == "demo_viewer"
    assert {perm.code for perm in demo_role.permissions} == {
        "org:read",
        "project:read",
        "service:read",
    }
    assert has_demo_viewer_restriction(demo_user, db_session) is True

    _assert_403(
        lambda: organizations_api.create_organization(
            org_in=OrganizationCreate(name="Blocked Org"),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: projects_api.create_project(
            project_in=ProjectCreate(organization_id=demo_org.id, name="Blocked Proj"),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: incidents_api.verify_incident_generator(
            req=IncidentGeneratorVerifyRequest(service_id=ctx["service"].id),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: telemetry_api.verify_business_flow_mapper(
            req=BusinessFlowMappingRequest(service_id=ctx["service"].id),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: _run_async(
            governance_api.submit_governance_decision(
                request_id=ctx["gov_pending"].id,
                req=GovernanceDecisionRequest(
                    decision="APPROVE", reviewer="demo", justification="attempt"
                ),
                current_user=demo_user,
                db=db_session,
            )
        )
    )
    _assert_403(
        lambda: _run_async(
            remediation_api.retry_remediation_execution(
                execution_id=ctx["exec_failed"].id,
                req=RemediationRetryRequest(reason="attempt retry"),
                current_user=demo_user,
                db=db_session,
            )
        )
    )
    _assert_403(
        lambda: slo_api.create_slo(
            req=SLODefinitionCreate(slo_name="Evil SLO", slo_type="AVAILABILITY"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: post_mortem_api.submit_guardrail_decision(
            guardrail_id=ctx["guardrail"].id,
            req=GuardrailDecisionRequest(decision="APPROVE"),
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    )


def test_require_permission_and_governance_enforce_org_role_scope_and_preserve_owners(
    db_session,
):
    org_a = Organization(name="Org A", slug=f"org-a-{uuid.uuid4().hex[:6]}", is_demo=False)
    org_b = Organization(name="Org B", slug=f"org-b-{uuid.uuid4().hex[:6]}", is_demo=False)
    db_session.add_all([org_a, org_b])
    db_session.flush()

    perm_org_w = Permission(code="org:write", name="Org Write")
    perm_rem_e = Permission(code="remediation:execute", name="Remediation Execute")
    db_session.add_all([perm_org_w, perm_rem_e])
    db_session.flush()

    scoped_owner_a = Role(
        name="Owner A",
        code="owner",
        organization_id=org_a.id,
        is_system_role=False,
    )
    scoped_owner_a.permissions = [perm_org_w, perm_rem_e]

    sys_owner = Role(
        name="System Owner",
        code="owner",
        organization_id=None,
        is_system_role=True,
    )
    sys_owner.permissions = [perm_org_w, perm_rem_e]

    foreign_owner_b = Role(
        name="Owner B",
        code="owner",
        organization_id=org_b.id,
        is_system_role=False,
    )
    foreign_owner_b.permissions = [perm_org_w, perm_rem_e]

    valid_owner = User(
        email=f"owner-a-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("OwnerPass!123"),
        full_name="Org A Owner",
        is_active=True,
    )
    sys_owner_user = User(
        email=f"sys-owner-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("OwnerPass!123"),
        full_name="System Owner",
        is_active=True,
    )
    cross_org_user = User(
        email=f"cross-role-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("OwnerPass!123"),
        full_name="Cross Org Role User",
        is_active=True,
    )
    db_session.add_all(
        [scoped_owner_a, sys_owner, foreign_owner_b, valid_owner, sys_owner_user, cross_org_user]
    )
    db_session.flush()

    db_session.add_all(
        [
            OrganizationMember(
                organization_id=org_a.id,
                user_id=valid_owner.id,
                role_id=scoped_owner_a.id,
            ),
            OrganizationMember(
                organization_id=org_a.id,
                user_id=sys_owner_user.id,
                role_id=sys_owner.id,
            ),
            OrganizationMember(
                organization_id=org_a.id,
                user_id=cross_org_user.id,
                role_id=foreign_owner_b.id,
            ),
        ]
    )
    db_session.commit()

    # Valid org-scoped owner and system-role owner retain access.
    assert (
        RequirePermission("org:write")(
            organization_id=org_a.id, current_user=valid_owner, db=db_session
        )
        is True
    )
    assert (
        RequirePermission("org:write")(
            organization_id=org_a.id, current_user=sys_owner_user, db=db_session
        )
        is True
    )
    governance_api.verify_governance_decision_authorization(
        current_user=valid_owner,
        organization_id=org_a.id,
        sign_off_level="SRE_MANAGER",
        db=db_session,
    )
    governance_api.verify_governance_decision_authorization(
        current_user=sys_owner_user,
        organization_id=org_a.id,
        sign_off_level="SRE_MANAGER",
        db=db_session,
    )

    # Membership in org_a pointing to a Role owned by org_b is rejected.
    _assert_403(
        lambda: RequirePermission("org:write")(
            organization_id=org_a.id, current_user=cross_org_user, db=db_session
        )
    )
    _assert_403(
        lambda: governance_api.verify_governance_decision_authorization(
            current_user=cross_org_user,
            organization_id=org_a.id,
            sign_off_level="SRE_MANAGER",
            db=db_session,
        )
    )


def test_user_with_demo_viewer_and_ordinary_org_membership_remains_read_only(
    monkeypatch, db_session
):
    ctx = _setup_demo_and_foreign_context(monkeypatch, db_session)
    demo_user = ctx["user"]
    ordinary = ctx["foreign"]
    ordinary_org = ordinary["org"]

    ordinary_owner_role = Role(
        name="Ordinary Org Owner",
        code="owner",
        organization_id=ordinary_org.id,
        is_system_role=False,
    )
    db_session.add(ordinary_owner_role)
    db_session.flush()
    db_session.add(
        OrganizationMember(
            organization_id=ordinary_org.id,
            user_id=demo_user.id,
            role_id=ordinary_owner_role.id,
        )
    )
    db_session.commit()
    db_session.refresh(demo_user)

    assert has_demo_viewer_restriction(demo_user, db_session) is True
    assert (
        RequirePermission("org:read")(
            organization_id=ordinary_org.id, current_user=demo_user, db=db_session
        )
        is True
    )

    evals_before = db_session.query(ErrorBudgetEvaluationRecord).count()
    snapshots_before = db_session.query(ReliabilityScoreSnapshotRecord).count()
    _ = slo_api.get_slo_evaluations(
        slo_id=ordinary["slo"].id,
        organization_id=ordinary_org.id,
        current_user=demo_user,
        db=db_session,
    )
    _ = intelligence_api.get_intelligence_overview(
        current_user=demo_user,
        db=db_session,
    )
    assert db_session.query(ErrorBudgetEvaluationRecord).count() == evals_before
    assert db_session.query(ReliabilityScoreSnapshotRecord).count() == snapshots_before

    _assert_403(
        lambda: RequirePermission("org:write")(
            organization_id=ordinary_org.id, current_user=demo_user, db=db_session
        )
    )
    _assert_403(
        lambda: organizations_api.create_organization(
            org_in=OrganizationCreate(name="Bypass Org"),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: api_keys_api.list_api_keys(
            org_id=ordinary_org.id,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: projects_api.create_project(
            project_in=ProjectCreate(organization_id=ordinary_org.id, name="Bypass Proj"),
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: slo_api.create_slo(
            req=SLODefinitionCreate(slo_name="Bypass SLO", slo_type="AVAILABILITY"),
            organization_id=ordinary_org.id,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: incidents_api.verify_incident_generator(
            req=IncidentGeneratorVerifyRequest(service_id=ordinary["service"].id),
            organization_id=ordinary_org.id,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: post_mortem_api.submit_guardrail_decision(
            guardrail_id=ordinary["guardrail"].id,
            req=GuardrailDecisionRequest(decision="APPROVE"),
            organization_id=ordinary_org.id,
            current_user=demo_user,
            db=db_session,
        )
    )
    _assert_403(
        lambda: _run_async(
            governance_api.submit_governance_decision(
                request_id=ordinary["governance"].id,
                req=GovernanceDecisionRequest(
                    decision="APPROVE", reviewer="bypass", justification="bypass attempt"
                ),
                current_user=demo_user,
                db=db_session,
            )
        )
    )
    db_session.refresh(ordinary["governance"])
    assert ordinary["governance"].status == "PENDING"
    _assert_403(
        lambda: _run_async(
            remediation_api.retry_remediation_execution(
                execution_id=ordinary["execution"].id,
                req=RemediationRetryRequest(reason="bypass"),
                current_user=demo_user,
                db=db_session,
            )
        )
    )

    with pytest.raises(RuntimeError):
        init_db_mod.init_public_demo_account(db_session)


def test_ordinary_non_demo_org_owner_can_submit_governance_decision(
    monkeypatch, db_session
):
    _configure_prod_demo_settings(
        monkeypatch,
        environment="production",
        enabled=False,
        demo_email="unused@rootguard.example",
        demo_password=STRONG_DEMO_PW,
    )

    async def _noop_worker(*_args, **_kwargs):
        return None

    monkeypatch.setattr(
        governance_api,
        "process_remediation_execution_closed_loop",
        _noop_worker,
    )

    ordinary = _seed_foreign_tenant(db_session)
    ordinary_org = ordinary["org"]
    owner_role = Role(
        name="Owner",
        code="owner",
        organization_id=ordinary_org.id,
        is_system_role=False,
    )
    owner_user = User(
        email=f"ordinary-owner-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("OwnerPass!123"),
        full_name="Ordinary Owner",
        is_active=True,
        is_superuser=False,
    )
    db_session.add_all([owner_role, owner_user])
    db_session.flush()
    db_session.add(
        OrganizationMember(
            organization_id=ordinary_org.id,
            user_id=owner_user.id,
            role_id=owner_role.id,
        )
    )
    db_session.commit()
    db_session.refresh(owner_user)

    resp = _run_async(
        governance_api.submit_governance_decision(
            request_id=ordinary["governance"].id,
            req=GovernanceDecisionRequest(
                decision="APPROVE",
                reviewer=owner_user.email,
                justification="Legitimate owner approval",
            ),
            current_user=owner_user,
            db=db_session,
        )
    )
    assert resp.status == "APPROVED"
    assert resp.reviewer == owner_user.email
    db_session.refresh(ordinary["incident"])
    assert ordinary["incident"].status == "EXECUTING_REMEDIATION"


def test_governance_signoff_modes_block_demo_viewer_shortcuts_and_preserve_non_demo_rules(
    monkeypatch, db_session
):
    ctx = _setup_demo_and_foreign_context(monkeypatch, db_session)
    demo_user = ctx["user"]
    ordinary = ctx["foreign"]
    ordinary_org = ordinary["org"]

    secops_role = Role(
        name="SecOps Lead",
        code="secops_lead",
        organization_id=ordinary_org.id,
        is_system_role=False,
    )
    owner_role = Role(
        name="Owner",
        code="owner",
        organization_id=ordinary_org.id,
        is_system_role=False,
    )
    db_session.add_all([secops_role, owner_role])
    db_session.flush()

    # Give demo_user a secops_lead membership in ordinary_org AND test superuser break-glass flag.
    db_session.add(
        OrganizationMember(
            organization_id=ordinary_org.id,
            user_id=demo_user.id,
            role_id=secops_role.id,
        )
    )
    demo_user.is_superuser = True
    db_session.commit()
    db_session.refresh(demo_user)

    for mode in (
        "TEAM_LEAD",
        "SRE_MANAGER",
        "DIRECTOR",
        "EXECUTIVE",
        "SECOPS_LEAD",
        "DUAL_PERSON",
        "NONE",
        "AUTOMATED",
    ):
        _assert_403(
            lambda m=mode: governance_api.verify_governance_decision_authorization(
                current_user=demo_user,
                organization_id=ordinary_org.id,
                sign_off_level=m,
                db=db_session,
            )
        )
        ordinary["governance"].sign_off_level = mode
        db_session.commit()
        _assert_403(
            lambda: _run_async(
                governance_api.submit_governance_decision(
                    request_id=ordinary["governance"].id,
                    req=GovernanceDecisionRequest(
                        decision="APPROVE", reviewer="bypass", justification="shortcut attempt"
                    ),
                    current_user=demo_user,
                    db=db_session,
                )
            )
        )

    # Restore non-demo users to verify legitimate superuser, owner, and secops_lead rules remain intact.
    non_demo_su = User(
        email=f"su-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("SuperPass!123"),
        full_name="Legit Superuser",
        is_active=True,
        is_superuser=True,
    )
    non_demo_secops = User(
        email=f"secops-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("SecOpsPass!123"),
        full_name="Legit SecOps",
        is_active=True,
        is_superuser=False,
    )
    non_demo_owner = User(
        email=f"owner-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("OwnerPass!123"),
        full_name="Legit Owner",
        is_active=True,
        is_superuser=False,
    )
    db_session.add_all([non_demo_su, non_demo_secops, non_demo_owner])
    db_session.flush()
    db_session.add_all(
        [
            OrganizationMember(
                organization_id=ordinary_org.id,
                user_id=non_demo_secops.id,
                role_id=secops_role.id,
            ),
            OrganizationMember(
                organization_id=ordinary_org.id,
                user_id=non_demo_owner.id,
                role_id=owner_role.id,
            ),
        ]
    )
    db_session.commit()

    governance_api.verify_governance_decision_authorization(
        current_user=non_demo_su,
        organization_id=ordinary_org.id,
        sign_off_level="SRE_MANAGER",
        db=db_session,
    )
    governance_api.verify_governance_decision_authorization(
        current_user=non_demo_secops,
        organization_id=ordinary_org.id,
        sign_off_level="SECOPS_LEAD",
        db=db_session,
    )
    governance_api.verify_governance_decision_authorization(
        current_user=non_demo_owner,
        organization_id=ordinary_org.id,
        sign_off_level="EXECUTIVE",
        db=db_session,
    )

    for blocked_mode in ("SECOPS_LEAD", "DUAL_PERSON", "NONE", "AUTOMATED"):
        _assert_403(
            lambda m=blocked_mode: governance_api.verify_governance_decision_authorization(
                current_user=non_demo_su,
                organization_id=ordinary_org.id,
                sign_off_level=m,
                db=db_session,
            )
        )
        _assert_403(
            lambda m=blocked_mode: governance_api.verify_governance_decision_authorization(
                current_user=non_demo_owner,
                organization_id=ordinary_org.id,
                sign_off_level=m,
                db=db_session,
            )
        )


def test_require_permission_blocks_superuser_with_demo_viewer_membership_and_preserves_non_demo_superuser(
    monkeypatch, db_session
):
    ctx = _setup_demo_and_foreign_context(monkeypatch, db_session)
    demo_user = ctx["user"]
    demo_org = ctx["org"]
    foreign_org = ctx["foreign"]["org"]

    demo_user.is_superuser = True
    db_session.commit()
    db_session.refresh(demo_user)

    _assert_403(
        lambda: RequirePermission("org:write")(
            organization_id=demo_org.id, current_user=demo_user, db=db_session
        )
    )
    _assert_403(
        lambda: RequirePermission("org:write")(
            organization_id=foreign_org.id, current_user=demo_user, db=db_session
        )
    )
    _assert_403(
        lambda: RequirePermission("remediation:execute")(
            organization_id=demo_org.id, current_user=demo_user, db=db_session
        )
    )
    _assert_403(
        lambda: projects_api.create_project(
            project_in=ProjectCreate(organization_id=demo_org.id, name="Blocked SU Project"),
            current_user=demo_user,
            db=db_session,
        )
    )

    legit_su = User(
        email=f"legit-su-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("SuperPass!123"),
        full_name="Legit Non-Demo Superuser",
        is_active=True,
        is_superuser=True,
    )
    db_session.add(legit_su)
    db_session.commit()
    db_session.refresh(legit_su)

    assert (
        RequirePermission("org:write")(
            organization_id=foreign_org.id, current_user=legit_su, db=db_session
        )
        is True
    )
    assert (
        RequirePermission("remediation:execute")(
            organization_id=foreign_org.id, current_user=legit_su, db=db_session
        )
        is True
    )
