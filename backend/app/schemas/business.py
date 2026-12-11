"""Business, organization, membership and settings schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.enums import BusinessStatus, UserRole

_SLUG_RE = __import__("re").compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _normalise_slug(value: str) -> str:
    value = value.strip().lower()
    if not _SLUG_RE.match(value):
        raise ValueError(
            "slug must be lowercase alphanumeric words separated by single hyphens"
        )
    return value


class OrganizationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    created_at: datetime


class BusinessCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    slug: str = Field(min_length=2, max_length=255)
    description: str | None = None
    category: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=500)
    timezone: str = Field(default="UTC", max_length=64)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    website: str | None = Field(default=None, max_length=500)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str) -> str:
        return _normalise_slug(value)


class BusinessUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    category: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=500)
    timezone: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    website: str | None = Field(default=None, max_length=500)
    logo: str | None = Field(default=None, max_length=500)
    public_booking_enabled: bool | None = None
    status: BusinessStatus | None = None


class BusinessRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    category: str | None
    address: str | None
    timezone: str
    phone: str | None
    email: str | None
    website: str | None
    logo: str | None
    public_booking_enabled: bool
    status: BusinessStatus
    created_at: datetime
    role: UserRole | None = None


class BusinessSettingsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    receptionist_name: str
    tone: str
    greeting: str | None
    default_currency: str
    min_notice_minutes: int
    max_advance_days: int
    cancellation_notice_hours: int
    slot_interval_minutes: int
    allow_any_staff: bool
    conversation_history_enabled: bool


class BusinessSettingsUpdate(BaseModel):
    receptionist_name: str | None = Field(default=None, max_length=100)
    tone: str | None = Field(default=None, max_length=50)
    greeting: str | None = None
    default_currency: str | None = Field(default=None, min_length=3, max_length=3)
    min_notice_minutes: int | None = Field(default=None, ge=0, le=10080)
    max_advance_days: int | None = Field(default=None, ge=1, le=730)
    cancellation_notice_hours: int | None = Field(default=None, ge=0, le=8760)
    slot_interval_minutes: int | None = Field(default=None, ge=5, le=120)
    allow_any_staff: bool | None = None
    conversation_history_enabled: bool | None = None


class BusinessMemberCreate(BaseModel):
    email: EmailStr
    role: UserRole = UserRole.BUSINESS_STAFF


class BusinessMemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    user_id: uuid.UUID
    role: UserRole
    created_at: datetime
    user_email: EmailStr | None = None
    user_full_name: str | None = None
