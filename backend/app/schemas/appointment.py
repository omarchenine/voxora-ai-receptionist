"""Appointment and availability schemas (tenant-scoped)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import AppointmentSource, AppointmentStatus


class AvailabilitySlotRead(BaseModel):
    start_at: datetime
    end_at: datetime
    staff_id: uuid.UUID | None
    staff_name: str | None


class AppointmentCreate(BaseModel):
    service_id: uuid.UUID
    staff_id: uuid.UUID | None = None
    start_at: datetime
    customer_name: str = Field(min_length=1, max_length=255)
    customer_phone: str | None = Field(default=None, max_length=50)
    customer_email: EmailStr | None = None
    notes: str | None = None


class AppointmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    customer_id: uuid.UUID | None
    service_id: uuid.UUID
    staff_id: uuid.UUID | None
    start_at: datetime
    end_at: datetime
    status: AppointmentStatus
    source: AppointmentSource
    notes: str | None
    created_at: datetime
    # Convenience fields resolved by the route layer.
    customer_name: str | None = None
    customer_phone: str | None = None
    customer_email: str | None = None
    service_name: str | None = None
    staff_name: str | None = None


class AppointmentUpdate(BaseModel):
    status: AppointmentStatus | None = None
    notes: str | None = None


class AppointmentReschedule(BaseModel):
    start_at: datetime
    staff_id: uuid.UUID | None = None


class AvailabilityQuery(BaseModel):
    service_id: uuid.UUID
    from_date: date
    days: int = Field(default=1, ge=1, le=31)
    staff_id: uuid.UUID | None = None
