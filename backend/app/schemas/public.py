"""Public (unauthenticated) booking schemas.

These deliberately expose only the fields a customer needs — never internal ids of
other tenants' data beyond the public business/ service/ staff ids required to book.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import AppointmentStatus


class PublicBusinessRead(BaseModel):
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
    receptionist_name: str
    greeting: str | None


class PublicServiceRead(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    duration_minutes: int
    price: float
    currency: str


class PublicStaffRead(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None


class PublicAvailabilitySlot(BaseModel):
    start_at: datetime
    end_at: datetime
    staff_id: uuid.UUID | None
    staff_name: str | None


class PublicBookingCreate(BaseModel):
    service_id: uuid.UUID
    staff_id: uuid.UUID | None = None
    start_at: datetime
    customer_name: str = Field(min_length=1, max_length=255)
    customer_phone: str | None = Field(default=None, max_length=50)
    customer_email: EmailStr | None = None
    notes: str | None = None


class PublicAppointmentRead(BaseModel):
    id: uuid.UUID
    start_at: datetime
    end_at: datetime
    status: AppointmentStatus
    service_name: str | None
    staff_name: str | None
    customer_name: str | None
