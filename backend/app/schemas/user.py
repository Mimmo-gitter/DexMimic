from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

RoleName = Literal["operator", "researcher", "maintainer"]


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: RoleName
    description: str


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    role_name: RoleName = "operator"


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    role_name: RoleName | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    is_active: bool
    preferred_locale: str = "uk-UA"
    preferred_timezone: str = "Europe/Kyiv"
    preferred_unit_system: str = "metric"
    gdpr_consent_at: datetime | None = None
    gdpr_consent_version: str | None = None
    anonymized_at: datetime | None = None
    role: RoleRead
    created_at: datetime
    updated_at: datetime
