"""Pydantic Schemas for API Key Management and Onboarding."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class ApiKeyCreateRequest(BaseModel):
    """Request schema for generating a new organization or service-scoped API key."""

    name: str = Field(..., min_length=2, max_length=128, description="Human-readable identifier for the key")
    service_id: Optional[UUID] = Field(None, description="Optional service scope to restrict key authority")
    expires_in_days: Optional[int] = Field(None, ge=1, le=365, description="Optional key TTL in days")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Custom metadata for auditing")


class ApiKeyCreatedResponse(BaseModel):
    """Response returned upon API key generation. Displays the plaintext secret once."""

    id: str
    name: str
    prefix: str
    api_key: str = Field(..., description="Full plaintext API key. Displayed ONLY once upon creation.")
    organization_id: str
    service_id: Optional[str] = None
    created_at: str
    expires_at: Optional[str] = None
    integration_instructions: Dict[str, Any] = Field(
        ..., description="Copyable cURL, Python, and Node.js integration snippets"
    )

    model_config = ConfigDict(from_attributes=True)


class ApiKeyMetadataResponse(BaseModel):
    """Metadata representation of an API key, strictly omitting secrets and hashes."""

    id: str
    name: str
    prefix: str
    organization_id: str
    service_id: Optional[str] = None
    is_active: bool
    created_at: str
    expires_at: Optional[str] = None
    last_used_at: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

    model_config = ConfigDict(from_attributes=True)


class ApiKeyRevokeResponse(BaseModel):
    """Response returned upon revoking an API key."""

    id: str
    name: str
    is_active: bool
    message: str
