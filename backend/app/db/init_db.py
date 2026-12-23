"""Database Initializer & Demo User Provisioning."""

from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.core.config import (
    is_production_like_environment,
    settings,
    validate_demo_account_settings,
)
from app.core.security import get_password_hash
from app.models.identity import Organization, OrganizationMember, Permission, Role, User

PUBLIC_DEMO_ORG_NAME = "RootGuard Public Demo"
PUBLIC_DEMO_ORG_SLUG = "rootguard-public-demo"
PUBLIC_DEMO_ROLE_CODE = "demo_viewer"
PUBLIC_DEMO_ROLE_NAME = "Demo Viewer"
PUBLIC_DEMO_READ_PERMISSIONS = (
    ("org:read", "Organization Read"),
    ("project:read", "Project Read"),
    ("service:read", "Service Read"),
)


def init_demo_user(db: Session) -> None:
    """Idempotently provision default demo admin user in non-production environments only."""
    if is_production_like_environment(getattr(settings, "ENVIRONMENT", "development")):
        return

    demo_email = "admin@rootguard.io"
    existing = db.query(User).filter(User.email == demo_email).first()
    if existing:
        return

    hashed_pwd = get_password_hash("password")
    demo_user = User(
        email=demo_email,
        hashed_password=hashed_pwd,
        full_name="Enterprise Admin",
        is_active=True,
        is_superuser=True,
    )
    db.add(demo_user)
    db.commit()
    db.refresh(demo_user)

    # Ensure default organization
    default_org = db.query(Organization).filter(Organization.slug == "rootguard-enterprise").first()
    if not default_org:
        default_org = db.query(Organization).first()
    if not default_org:
        default_org = Organization(
            name="RootGuard Enterprise",
            slug="rootguard-enterprise",
        )
        db.add(default_org)
        db.commit()
        db.refresh(default_org)

    role = db.query(Role).filter(Role.organization_id == default_org.id, Role.code == "owner").first()
    if not role:
        role = Role(name="Owner", code="owner", organization_id=default_org.id)
        db.add(role)
        db.commit()
        db.refresh(role)

    mem = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.user_id == demo_user.id,
            OrganizationMember.organization_id == default_org.id,
        )
        .first()
    )
    if not mem:
        mem = OrganizationMember(
            user_id=demo_user.id,
            organization_id=default_org.id,
            role_id=role.id,
        )
        db.add(mem)
        db.commit()


def _seed_public_demo_workspace_if_empty(db: Session, demo_org: Organization) -> None:
    """Idempotently populate isolated read-only demo workspace entities when empty."""
    from app.models.governance import GovernanceApprovalRequest
    from app.models.incident import IncidentRecord
    from app.models.project_management import (
        BusinessFlow,
        Environment,
        Project,
        Service,
        ServiceConnection,
    )
    from app.models.remediation import RemediationExecutionRecord
    from app.models.slo import SLODefinitionRecord
    from app.models.telemetry import TelemetryEvent, TelemetrySource

    existing_project = (
        db.query(Project).filter(Project.organization_id == demo_org.id).first()
    )
    if existing_project:
        return

    project = Project(
        organization_id=demo_org.id,
        name="rootguard-public-demo",
        description="RootGuard Enterprise Public Demonstration Workspace",
    )
    db.add(project)
    db.flush()

    env = Environment(
        project_id=project.id,
        name="production",
        environment_type="PROD",
        region="us-east-1",
    )
    db.add(env)
    db.flush()

    svc_gateway = Service(
        environment_id=env.id,
        name="payment-gateway",
        service_type="MICROSERVICE",
        criticality="CRITICAL",
        health_status="DEGRADED",
        endpoint_url="https://payment.demo.internal/v1/checkout",
    )
    svc_auth = Service(
        environment_id=env.id,
        name="auth-service",
        service_type="MICROSERVICE",
        criticality="HIGH",
        health_status="HEALTHY",
        endpoint_url="https://auth.demo.internal/v1/verify",
    )
    svc_db = Service(
        environment_id=env.id,
        name="db-cluster",
        service_type="DATABASE",
        criticality="CRITICAL",
        health_status="HEALTHY",
        endpoint_url="postgresql://db.demo.internal:5432/main",
    )
    db.add_all([svc_gateway, svc_auth, svc_db])
    db.flush()

    flow = BusinessFlow(
        environment_id=env.id,
        name="checkout-flow",
        description="Core payment checkout transaction flow",
        sla_max_latency_ms=1000,
        status="ACTIVE",
        is_active=True,
    )
    db.add(flow)
    db.flush()

    db.add_all(
        [
            ServiceConnection(
                business_flow_id=flow.id,
                source_service_id=svc_gateway.id,
                target_service_id=svc_auth.id,
                connection_type="HTTP",
            ),
            ServiceConnection(
                business_flow_id=flow.id,
                source_service_id=svc_auth.id,
                target_service_id=svc_db.id,
                connection_type="DATABASE",
            ),
        ]
    )

    source = TelemetrySource(
        organization_id=demo_org.id,
        name="otel-demo-collector",
        source_type="OTLP",
        is_active=True,
    )
    db.add(source)
    db.flush()

    db.add(
        TelemetryEvent(
            organization_id=demo_org.id,
            source_id=source.id,
            service_id=svc_gateway.id,
            business_flow_id=flow.id,
            event_type="METRIC",
            metric_name="http_request_p99_latency_ms",
            metric_value=840.0,
            unit="ms",
            latency_ms=840.0,
            error_count=3,
            request_count=100,
            status_code=503,
            timestamp=datetime.now(timezone.utc),
        )
    )

    slo_id = f"SLO-DEMO-{str(demo_org.id)[:8].upper()}"
    db.add(
        SLODefinitionRecord(
            id=slo_id,
            organization_id=demo_org.id,
            service_id=str(svc_gateway.id),
            business_flow_id=str(flow.id),
            slo_name="Payment Gateway 99% Availability & Latency",
            slo_type="ERROR_RATE",
            target_percentage=99.0,
            threshold_value=5.0,
            comparison_operator="<=",
            evaluation_window_minutes=43200,
            minimum_sample_count=5,
            status="ACTIVE",
        )
    )

    inc_id = f"INC-DEMO-{str(demo_org.id)[:8].upper()}"
    db.add(
        IncidentRecord(
            id=inc_id,
            organization_id=demo_org.id,
            service_id=svc_gateway.id,
            service_name=svc_gateway.name,
            title="Payment Gateway Elevated Latency & Pool Saturation (Demo)",
            description="Pre-seeded read-only demonstration incident for public showcase.",
            severity="HIGH",
            status="RESOLVED",
            p99_latency_ms=840.0,
            error_rate=3.0,
            error_rate_provenance="TELEMETRY_VERIFIED",
        )
    )

    gov_id = f"REQ-DEMO-{str(demo_org.id)[:8].upper()}"
    db.add(
        GovernanceApprovalRequest(
            id=gov_id,
            organization_id=demo_org.id,
            incident_id=inc_id,
            service_name=svc_gateway.name,
            remediation_plan_id=f"PLAN-DEMO-{str(demo_org.id)[:8].upper()}",
            action_title="Enable Ingress Rate Limiting on payment-gateway",
            risk_level="LOW",
            sign_off_level="TEAM_LEAD",
            status="APPROVED",
            reviewer="sre-lead@rootguard.io",
            justification="Pre-seeded demonstration governance record.",
        )
    )

    exec_id = f"REM-DEMO-{str(demo_org.id)[:8].upper()}"
    db.add(
        RemediationExecutionRecord(
            id=exec_id,
            organization_id=demo_org.id,
            incident_id=inc_id,
            remediation_plan_id=f"PLAN-DEMO-{str(demo_org.id)[:8].upper()}",
            governance_request_id=gov_id,
            status="SUCCESS",
            current_step=1,
            total_steps=1,
            step_details=[
                {
                    "step_number": 1,
                    "name": "Enable Ingress Rate Limiting on payment-gateway",
                    "action": "RATE_LIMIT",
                    "status": "COMPLETED",
                }
            ],
            health_verification_status="PASSED",
            health_score_post=96.5,
        )
    )
    db.commit()


def init_public_demo_account(db: Session) -> None:
    """Idempotently provision an isolated, strictly read-only public demo organization and user."""
    if not bool(getattr(settings, "ENABLE_PUBLIC_DEMO_ACCOUNT", False)):
        return

    validate_demo_account_settings(settings)

    demo_email = (settings.DEMO_USER_EMAIL or "").strip()
    demo_password = (settings.DEMO_USER_PASSWORD or "").strip()

    # 1. Resolve or provision dedicated is_demo=True organization without hijacking an ordinary org
    demo_org = (
        db.query(Organization)
        .filter(Organization.slug == PUBLIC_DEMO_ORG_SLUG)
        .first()
    )
    if demo_org is not None:
        if not demo_org.is_demo or demo_org.name != PUBLIC_DEMO_ORG_NAME:
            raise RuntimeError(
                "Existing organization conflicts with dedicated public demo organization identity."
            )
    else:
        demo_org = Organization(
            name=PUBLIC_DEMO_ORG_NAME,
            slug=PUBLIC_DEMO_ORG_SLUG,
            is_demo=True,
            is_active=True,
        )
        db.add(demo_org)
        db.flush()

    # 2. Resolve or provision least-privilege demo_viewer role scoped to demo_org
    demo_role = (
        db.query(Role)
        .filter(Role.organization_id == demo_org.id, Role.code == PUBLIC_DEMO_ROLE_CODE)
        .first()
    )
    if demo_role is None:
        demo_role = Role(
            name=PUBLIC_DEMO_ROLE_NAME,
            code=PUBLIC_DEMO_ROLE_CODE,
            description="Strictly read-only public demonstration viewer role.",
            is_system_role=False,
            organization_id=demo_org.id,
        )
        db.add(demo_role)
        db.flush()

    read_perms = []
    for perm_code, perm_name in PUBLIC_DEMO_READ_PERMISSIONS:
        perm = db.query(Permission).filter(Permission.code == perm_code).first()
        if perm is None:
            perm = Permission(
                name=perm_name,
                code=perm_code,
                description=f"Read-only {perm_code} permission for demo viewer",
            )
            db.add(perm)
            db.flush()
        read_perms.append(perm)
    demo_role.permissions = read_perms
    db.flush()

    # 3. Resolve or provision demo user without overwriting passwords or hijacking ordinary accounts
    existing_user = db.query(User).filter(User.email == demo_email).first()
    if existing_user is not None:
        if existing_user.is_superuser:
            db.rollback()
            raise RuntimeError(
                "Configured DEMO_USER_EMAIL conflicts with an existing superuser account."
            )
        memberships = (
            db.query(OrganizationMember)
            .filter(OrganizationMember.user_id == existing_user.id)
            .all()
        )
        if len(memberships) != 1 or memberships[0].organization_id != demo_org.id:
            db.rollback()
            raise RuntimeError(
                "Configured DEMO_USER_EMAIL conflicts with an existing ordinary user account."
            )
        assigned_role = db.query(Role).filter(Role.id == memberships[0].role_id).first()
        if (
            not assigned_role
            or assigned_role.organization_id != demo_org.id
            or assigned_role.id != demo_role.id
        ):
            db.rollback()
            raise RuntimeError(
                "Configured DEMO_USER_EMAIL conflicts with an existing elevated or mis-scoped role assignment."
            )
        expected_codes = {code for code, _ in PUBLIC_DEMO_READ_PERMISSIONS}
        if {perm.code for perm in assigned_role.permissions} != expected_codes:
            db.rollback()
            raise RuntimeError(
                "Configured DEMO_USER_EMAIL role retains unexpected permissions."
            )
    else:
        demo_user = User(
            email=demo_email,
            hashed_password=get_password_hash(demo_password),
            full_name="RootGuard Demo Viewer",
            is_active=True,
            is_superuser=False,
        )
        db.add(demo_user)
        db.flush()
        db.add(
            OrganizationMember(
                organization_id=demo_org.id,
                user_id=demo_user.id,
                role_id=demo_role.id,
            )
        )

    db.commit()
    _seed_public_demo_workspace_if_empty(db, demo_org)
