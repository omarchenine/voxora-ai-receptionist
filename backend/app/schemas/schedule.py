"""Holiday and schedule-exception schemas."""

from __future__ import annotations

import uuid
from datetime import date, time

from pydantic import BaseModel, ConfigDict, Field, model_validator


class BusinessHolidayCreate(BaseModel):
    holiday_date: date
    name: str = Field(min_length=1, max_length=255)


class BusinessHolidayRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    holiday_date: date
    name: str


class ScheduleExceptionCreate(BaseModel):
    exception_date: date
    staff_id: uuid.UUID | None = None
    is_closed: bool = True
    start_time: time | None = None
    end_time: time | None = None
    reason: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validate_window(self) -> "ScheduleExceptionCreate":
        if not self.is_closed:
            if self.start_time is None or self.end_time is None:
                raise ValueError("start_time and end_time are required for open exceptions")
            if self.start_time >= self.end_time:
                raise ValueError("start_time must be before end_time")
        return self


class ScheduleExceptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    staff_id: uuid.UUID | None
    exception_date: date
    is_closed: bool
    start_time: time | None
    end_time: time | None
    reason: str | None
