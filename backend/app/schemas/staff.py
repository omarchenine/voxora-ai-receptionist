"""Staff, availability and business-hours schemas."""

from __future__ import annotations

import uuid
from datetime import time

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class StaffCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    title: str | None = Field(default=None, max_length=150)
    active: bool = True
    service_ids: list[uuid.UUID] = Field(default_factory=list)


class StaffUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    title: str | None = Field(default=None, max_length=150)
    active: bool | None = None
    service_ids: list[uuid.UUID] | None = None


class StaffRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    email: EmailStr | None
    phone: str | None
    title: str | None
    active: bool
    service_ids: list[uuid.UUID] = Field(default_factory=list)


class StaffAvailabilityUpsert(BaseModel):
    """Replace a staff member's weekly availability with this complete set."""

    slots: list["StaffAvailabilitySlot"]


class StaffAvailabilitySlot(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start_time: time
    end_time: time
    is_available: bool = True


class StaffAvailabilityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    staff_id: uuid.UUID
    weekday: int
    start_time: time
    end_time: time
    is_available: bool


class BusinessHoursUpsert(BaseModel):
    """Replace the business weekly hours with this complete set."""

    slots: list["BusinessHoursSlot"]


class BusinessHoursSlot(BaseModel):
    weekday: int = Field(ge=0, le=6)
    is_closed: bool = False
    open_time: time = time(9, 0)
    close_time: time = time(17, 0)


class BusinessHoursRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    weekday: int
    is_closed: bool
    open_time: time
    close_time: time
