"""Platform administration and business analytics schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.enums import BusinessStatus, UserRole


class AdminBusinessRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    category: str | None
    timezone: str
    public_booking_enabled: bool
    status: BusinessStatus
    created_at: datetime
    owner_email: str | None = None
    owner_name: str | None = None
    appointment_count: int = 0
    conversation_count: int = 0


class AdminUserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    is_platform_admin: bool
    created_at: datetime
    business_count: int = 0


class AdminMetricsResponse(BaseModel):
    total_users: int
    total_businesses: int
    total_appointments: int
    total_conversations: int
    active_businesses: int
    suspended_businesses: int


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    action: str
    entity_type: str | None
    entity_id: str | None
    details: dict[str, Any] | None
    created_at: datetime


class BusinessAnalyticsRead(BaseModel):
    total_appointments: int
    confirmed_appointments: int
    cancelled_appointments: int
    completed_appointments: int
    total_customers: int
    total_conversations: int
    appointments_by_service: list[dict[str, Any]]
    appointments_by_staff: list[dict[str, Any]]
    appointments_by_source: list[dict[str, Any]]
    conversations_by_channel: list[dict[str, Any]]
