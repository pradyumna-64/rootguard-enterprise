"""Pydantic v2 Schemas for Identity Module."""

from datetime import datetime
from typing import List, Optional
from uuid import UUID
from pydantic import BaseModel, EmailStr, Field, ConfigDict


# --- Token Schemas ---
class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class TokenPayload(BaseModel):
    sub: Optional[str] = None
    type: Optional[str] = None


class RefreshTokenRequest(BaseModel):
    refresh_token: str


# --- Permission Schemas ---
class PermissionBase(BaseModel):
    name: str
    code: str
    description: Optional[str] = None


class PermissionOut(PermissionBase):
    id: UUID
    model_config = ConfigDict(from_attributes=True)


# --- Role Schemas ---
class RoleBase(BaseModel):
    name: str
    code: str
    description: Optional[str] = None


class RoleOut(RoleBase):
    id: UUID
    is_system_role: bool
    organization_id: Optional[UUID] = None
    permissions: List[PermissionOut] = []
    model_config = ConfigDict(from_attributes=True)


# --- User Schemas ---
class UserBase(BaseModel):
    email: EmailStr
    full_name: str


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserOut(UserBase):
    id: UUID
    is_active: bool
    is_superuser: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


# --- Organization Schemas ---
class OrganizationBase(BaseModel):
    name: str


class OrganizationCreate(OrganizationBase):
    slug: Optional[str] = None


class OrganizationUpdate(BaseModel):
    name: Optional[str] = None
    slug: Optional[str] = None
    is_active: Optional[bool] = None


class OrganizationOut(OrganizationBase):
    id: UUID
    slug: str
    is_active: bool
    is_demo: bool = False
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class OrganizationMemberOut(BaseModel):
    id: UUID
    organization_id: UUID
    user_id: UUID
    joined_at: datetime
    role: RoleOut
    organization: OrganizationOut
    model_config = ConfigDict(from_attributes=True)


class UserProfileOut(UserOut):
    memberships: List[OrganizationMemberOut] = []
    model_config = ConfigDict(from_attributes=True)


class OrganizationInviteRequest(BaseModel):
    email: EmailStr
    role_code: str = "org_member"


class OrganizationInviteResponse(BaseModel):
    message: str
    organization_id: UUID
    invited_email: EmailStr
    role_code: str
