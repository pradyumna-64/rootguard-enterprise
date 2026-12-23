"""FastAPI Dependency Injection Helpers & Permission Middleware."""

from datetime import datetime, timezone
from typing import Generator, List, Optional
from uuid import UUID
from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer, OAuth2PasswordBearer
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import decode_token, hash_api_key, verify_api_key_hash
from app.db.session import SessionLocal
from app.models.identity import ApiKey, User
from app.repositories.identity import OrganizationRepository, UserRepository

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)
http_bearer_scheme = HTTPBearer(auto_error=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session for request scope."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    db: Session = Depends(get_db),
    token_oauth2: Optional[str] = Depends(oauth2_scheme),
    token_bearer: Optional[HTTPAuthorizationCredentials] = Depends(http_bearer_scheme),
) -> User:
    """Extract and validate JWT access token to retrieve current User."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    token = token_oauth2 or (token_bearer.credentials if token_bearer else None)
    if not token:
        raise credentials_exception

    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise credentials_exception

    user_id_str: Optional[str] = payload.get("sub")
    if not user_id_str:
        raise credentials_exception

    try:
        user_id = UUID(user_id_str)
    except ValueError:
        raise credentials_exception

    user_repo = UserRepository(db)
    user = user_repo.get_by_id(user_id)
    if not user or not user.is_active:
        raise credentials_exception

    return user


class RequirePermission:
    """Permission Middleware dependency verifying user permissions within an Organization scope."""

    def __init__(self, required_permission: str):
        self.required_permission = required_permission

    def __call__(
        self,
        org_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> bool:
        if (
            self.required_permission not in PUBLIC_DEMO_ALLOWED_READ_PERMISSIONS
            and has_demo_viewer_restriction(current_user, db)
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Demo viewer accounts are strictly read-only.",
            )

        if current_user.is_superuser:
            return True

        target_org_id = org_id or organization_id
        if not target_org_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Organization context is required for permission check.",
            )

        org_repo = OrganizationRepository(db)
        member = org_repo.get_member(organization_id=target_org_id, user_id=current_user.id)
        if not member or not member.role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized for this organization.",
            )

        if member.organization_id != target_org_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized for this organization.",
            )

        if member.role.organization_id is not None and member.role.organization_id != target_org_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Role is not valid for this organization.",
            )

        # Admin and owner roles implicitly granted all permissions within organization
        if (member.role.code or "").lower() in ("org_admin", "owner", "admin"):
            return True

        # Check explicit permission code matching with support for canonical variants
        # (e.g. "org:read", "read", "org.read", "organization:read")
        permission_codes = {p.code for p in member.role.permissions}
        expected_codes = {self.required_permission}
        if ":" in self.required_permission:
            prefix, action = self.required_permission.split(":", 1)
            expected_codes.update({f"{prefix}.{action}", f"{prefix}:{action}"})
            if prefix in ("org", "organization"):
                expected_codes.update({action, f"org.{action}", f"org:{action}", f"organization.{action}", f"organization:{action}"})
        elif "." in self.required_permission:
            prefix, action = self.required_permission.split(".", 1)
            expected_codes.update({f"{prefix}:{action}", f"{prefix}.{action}"})
            if prefix in ("org", "organization"):
                expected_codes.update({action, f"org:{action}", f"org.{action}", f"organization:{action}", f"organization.{action}"})
        else:
            action = self.required_permission
            if action in ("read", "write"):
                expected_codes.update({f"org:{action}", f"org.{action}", f"organization:{action}", f"organization.{action}"})

        # Canonical operational domain aliases (strictly scoped to each domain, no generic write or cross-domain inheritance)
        if self.required_permission in ("incident:write", "incident.write"):
            expected_codes.update({"incident:update", "incident.update", "incident:write", "incident.write"})
        elif self.required_permission in ("remediation:execute", "remediation.execute"):
            expected_codes.update({"remediation:retry", "remediation.retry", "remediation:write", "remediation.write", "remediation:execute", "remediation.execute"})
        elif self.required_permission in ("slo:write", "slo.write"):
            expected_codes.update({"slo:create", "slo.create", "slo:write", "slo.write"})
        elif self.required_permission in ("policy:write", "policy.write"):
            expected_codes.update({"policy:decision", "policy.decision", "policy:write", "policy.write"})
        elif self.required_permission in ("guardrail:write", "guardrail.write"):
            expected_codes.update({
                "guardrail:decision", "guardrail.decision",
                "guardrail:activate", "guardrail.activate",
                "guardrail:deactivate", "guardrail.deactivate",
                "guardrail:write", "guardrail.write",
            })
        elif self.required_permission in ("project:write", "project.write"):
            expected_codes.update({"project:write", "project.write", "org:write", "org.write"})
        elif self.required_permission in ("project:read", "project.read"):
            expected_codes.update({"project:read", "project.read", "org:read", "org.read", "read"})
        elif self.required_permission in ("service:write", "service.write"):
            expected_codes.update({"service:write", "service.write", "project:write", "project.write", "org:write", "org.write"})
        elif self.required_permission in ("service:read", "service.read"):
            expected_codes.update({"service:read", "service.read", "project:read", "project.read", "org:read", "org.read", "read"})

        if not permission_codes.intersection(expected_codes):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: '{self.required_permission}'.",
            )

        return True


def get_permitted_organization_ids(current_user: User, db: Session) -> List[UUID]:
    """Resolve permitted organization IDs for user following platform-wide superuser and membership policy."""
    if current_user.is_superuser:
        from app.models.identity import Organization
        return [org.id for org in db.query(Organization).all()]
    return [m.organization_id for m in current_user.memberships]


def resolve_authorized_organization_id(
    organization_id: Optional[UUID],
    current_user: User,
    db: Session,
    param_name: str = "organization_id",
) -> UUID:
    """Resolve and authorize active organization ID.

    - Zero permitted organizations -> HTTP 403 Forbidden.
    - Multiple permitted organizations and organization_id is None -> HTTP 403 Forbidden.
    - organization_id provided but not in permitted organizations -> HTTP 403 Forbidden.
    - Exactly 1 permitted organization and organization_id is None -> that organization.
    """
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    permitted_org_id_strs = {str(oid) for oid in permitted_org_ids}

    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    if organization_id is not None:
        if str(organization_id) not in permitted_org_id_strs:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Not authorized for requested organization '{organization_id}'.",
            )
        return organization_id

    if len(permitted_org_ids) > 1:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"{param_name} is required when user belongs to multiple organizations.",
        )

    return permitted_org_ids[0]


def resolve_optional_organization_id(
    organization_id: Optional[UUID],
    current_user: User,
    db: Session,
) -> Optional[UUID]:
    """Validate optional explicit organization ID against permitted organizations.

    - organization_id is None -> None (service resolves canonical resource ownership).
    - organization_id not in permitted organizations -> HTTP 403 Forbidden.
    - organization_id in permitted organizations -> organization_id.
    """
    if organization_id is None:
        return None

    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    permitted_org_id_strs = {str(oid) for oid in permitted_org_ids}

    if str(organization_id) not in permitted_org_id_strs:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Not authorized for requested organization '{organization_id}'.",
        )

    return organization_id


DEMO_VIEWER_ROLE_CODE = "demo_viewer"
PUBLIC_DEMO_ALLOWED_READ_PERMISSIONS = frozenset({"org:read", "project:read", "service:read"})


def has_demo_viewer_restriction(current_user: User, db: Session) -> bool:
    """Return True if the authenticated user holds any membership with role code demo_viewer."""
    from app.models.identity import OrganizationMember, Role

    demo_membership = (
        db.query(OrganizationMember.id)
        .join(Role, OrganizationMember.role_id == Role.id)
        .filter(
            OrganizationMember.user_id == current_user.id,
            func.lower(func.trim(Role.code)) == DEMO_VIEWER_ROLE_CODE,
        )
        .first()
    )
    return demo_membership is not None


def enforce_not_demo_viewer(
    current_user: User,
    db: Session,
    detail: str = "Demo viewer accounts are strictly read-only.",
) -> None:
    """Raise HTTP 403 when the authenticated caller holds the read-only demo_viewer role."""
    if has_demo_viewer_restriction(current_user, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
        )


# --- Dedicated API Key Authentication for External Telemetry Agents ---

api_key_header_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)


class ApiKeyContext:
    """Authenticated tenant context derived from a validated API key."""

    def __init__(
        self,
        api_key: ApiKey,
        organization_id: UUID,
        service_id: Optional[UUID] = None,
    ):
        self.api_key = api_key
        self.organization_id = organization_id
        self.service_id = service_id
        self.key_name = api_key.name
        self.prefix = api_key.prefix


def get_api_key_context(
    api_key_header: Optional[str] = Depends(api_key_header_scheme),
    db: Session = Depends(get_db),
) -> ApiKeyContext:
    """Validate X-API-Key header and resolve owning tenant context.

    Rejects missing, malformed, revoked, or expired keys.
    Prevents API keys from being used to access user-scoped endpoints.
    """
    if not api_key_header or not api_key_header.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing required 'X-API-Key' authentication header.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    raw_key = api_key_header.strip()
    if not raw_key.startswith("rg_live_") or len(raw_key) < 24:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed API key format. Expected prefix 'rg_live_'.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    key_hash = hash_api_key(raw_key)
    api_key_record = (
        db.query(ApiKey)
        .filter(ApiKey.key_hash == key_hash)
        .first()
    )

    if not api_key_record or not verify_api_key_hash(raw_key, api_key_record.key_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key credentials.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    if not api_key_record.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key has been revoked.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    if api_key_record.expires_at:
        now = datetime.now(timezone.utc)
        exp = api_key_record.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if now > exp:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="API key has expired.",
                headers={"WWW-Authenticate": "ApiKey"},
            )

    if not api_key_record.organization or not api_key_record.organization.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Organization associated with this API key is inactive.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    # Update last_used_at timestamp safely
    try:
        api_key_record.last_used_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        db.rollback()

    return ApiKeyContext(
        api_key=api_key_record,
        organization_id=api_key_record.organization_id,
        service_id=api_key_record.service_id,
    )

