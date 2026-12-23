"""API Key Management API Router."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import RequirePermission, enforce_not_demo_viewer, get_current_user, get_db
from app.core.security import generate_api_key
from app.models.identity import ApiKey, Organization, User
from app.repositories.project_management import ServiceRepository
from app.schemas.api_key import (
    ApiKeyCreateRequest,
    ApiKeyCreatedResponse,
    ApiKeyMetadataResponse,
    ApiKeyRevokeResponse,
)
from app.services.audit_chain import AuditChainService

router = APIRouter(prefix="/organizations", tags=["API Keys", "Identity"])


@router.post(
    "/{org_id}/api-keys",
    response_model=ApiKeyCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(RequirePermission("organization:write"))],
    summary="Create a new API key for external telemetry ingestion",
)
def create_api_key(
    org_id: UUID,
    req: ApiKeyCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiKeyCreatedResponse:
    """Generate a new secure API key for the organization.

    The plaintext API key is returned ONLY once in this response and cannot be retrieved again.
    """
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Organization '{org_id}' not found.",
        )

    service_name = "my-service"
    if req.service_id:
        svc_repo = ServiceRepository(db)
        svc = svc_repo.get_by_id(req.service_id)
        if not svc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Specified service '{req.service_id}' not found.",
            )
        svc_org_id = svc_repo.get_organization_id_for_service(req.service_id)
        if svc_org_id is None or str(svc_org_id) != str(org_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Specified service '{req.service_id}' does not belong to organization '{org_id}'.",
            )
        service_name = svc.name

    expires_at = None
    if req.expires_in_days:
        expires_at = datetime.now(timezone.utc) + timedelta(days=req.expires_in_days)

    plaintext_key, prefix, key_hash = generate_api_key()

    api_key_record = ApiKey(
        id=uuid.uuid4(),
        name=req.name.strip(),
        prefix=prefix,
        key_hash=key_hash,
        organization_id=org_id,
        service_id=req.service_id,
        is_active=True,
        created_at=datetime.now(timezone.utc),
        expires_at=expires_at,
        metadata_json=req.metadata or {},
    )
    db.add(api_key_record)
    db.commit()
    db.refresh(api_key_record)

    # Log HMAC audit event
    AuditChainService.create_audit_entry(
        db=db,
        organization_id=org_id,
        event_type="API_KEY_CREATED",
        description=f"Generated API key '{api_key_record.name}' with prefix '{prefix}' (service scope: {req.service_id or 'ALL'})",
        actor=current_user.email,
        incident_id=None,
    )

    instructions = {
        "header": f"X-API-Key: {plaintext_key}",
        "endpoint": "/api/v1/telemetry/submit",
        "curl_example": (
            f'curl -X POST "http://localhost:8000/api/v1/telemetry/submit" \\\n'
            f'  -H "X-API-Key: {plaintext_key}" \\\n'
            f'  -H "Content-Type: application/json" \\\n'
            f'  -d \'{{"service_name": "{service_name}", "event_type": "LOG", "message": "Service healthy", "latency_ms": 35.2, "status_code": 200}}\''
        ),
        "python_example": (
            f"import requests\n\n"
            f'headers = {{"X-API-Key": "{plaintext_key}", "Content-Type": "application/json"}}\n'
            f'payload = {{"service_name": "{service_name}", "event_type": "LOG", "message": "Telemetry event", "latency_ms": 42.0, "status_code": 200}}\n'
            f'resp = requests.post("http://localhost:8000/api/v1/telemetry/submit", json=payload, headers=headers)\n'
            f"print(resp.status_code, resp.json())\n"
        ),
        "node_example": (
            f'const response = await fetch("http://localhost:8000/api/v1/telemetry/submit", {{\n'
            f'  method: "POST",\n'
            f'  headers: {{\n'
            f'    "Content-Type": "application/json",\n'
            f'    "X-API-Key": "{plaintext_key}"\n'
            f"  }},\n"
            f"  body: JSON.stringify({{\n"
            f'    service_name: "{service_name}",\n'
            f'    event_type: "LOG",\n'
            f'    message: "Service heartbeat",\n'
            f"    latency_ms: 38.5,\n"
            f"    status_code: 200\n"
            f"  }})\n"
            f"}});\n"
            f"console.log(await response.json());\n"
        ),
    }

    return ApiKeyCreatedResponse(
        id=str(api_key_record.id),
        name=api_key_record.name,
        prefix=api_key_record.prefix,
        api_key=plaintext_key,
        organization_id=str(api_key_record.organization_id),
        service_id=str(api_key_record.service_id) if api_key_record.service_id else None,
        created_at=api_key_record.created_at.isoformat(),
        expires_at=api_key_record.expires_at.isoformat() if api_key_record.expires_at else None,
        integration_instructions=instructions,
    )


@router.get(
    "/{org_id}/api-keys",
    response_model=List[ApiKeyMetadataResponse],
    dependencies=[Depends(RequirePermission("organization:read"))],
    summary="List all API keys metadata for an organization",
)
def list_api_keys(
    org_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ApiKeyMetadataResponse]:
    """Retrieve metadata for all API keys belonging to the organization.

    Plaintext secrets and cryptographic hashes are strictly omitted.
    """
    enforce_not_demo_viewer(
        current_user,
        db,
        detail="Demo viewer accounts cannot view or manage API keys.",
    )
    records = (
        db.query(ApiKey)
        .filter(ApiKey.organization_id == org_id)
        .order_by(ApiKey.created_at.desc())
        .all()
    )

    return [
        ApiKeyMetadataResponse(
            id=str(r.id),
            name=r.name,
            prefix=r.prefix,
            organization_id=str(r.organization_id),
            service_id=str(r.service_id) if r.service_id else None,
            is_active=r.is_active,
            created_at=r.created_at.isoformat() if r.created_at else "",
            expires_at=r.expires_at.isoformat() if r.expires_at else None,
            last_used_at=r.last_used_at.isoformat() if r.last_used_at else None,
            metadata=r.metadata_json or {},
        )
        for r in records
    ]


@router.delete(
    "/{org_id}/api-keys/{key_id}",
    response_model=ApiKeyRevokeResponse,
    dependencies=[Depends(RequirePermission("organization:write"))],
    summary="Revoke an existing API key",
)
def revoke_api_key(
    org_id: UUID,
    key_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiKeyRevokeResponse:
    """Revoke an active API key, immediately invalidating subsequent submissions."""
    api_key_record = (
        db.query(ApiKey)
        .filter(ApiKey.id == key_id, ApiKey.organization_id == org_id)
        .first()
    )

    if not api_key_record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"API key '{key_id}' not found in organization '{org_id}'.",
        )

    if not api_key_record.is_active:
        return ApiKeyRevokeResponse(
            id=str(api_key_record.id),
            name=api_key_record.name,
            is_active=False,
            message="API key is already revoked.",
        )

    api_key_record.is_active = False
    db.commit()

    # Log HMAC audit event
    AuditChainService.create_audit_entry(
        db=db,
        organization_id=org_id,
        event_type="API_KEY_REVOKED",
        description=f"Revoked API key '{api_key_record.name}' (prefix: '{api_key_record.prefix}')",
        actor=current_user.email,
        incident_id=None,
    )

    return ApiKeyRevokeResponse(
        id=str(api_key_record.id),
        name=api_key_record.name,
        is_active=False,
        message="API key successfully revoked.",
    )
