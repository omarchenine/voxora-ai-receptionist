"""Business hours, staff availability, holidays and exceptions (tenant-scoped)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.tenant import BusinessContext, get_business_context, require_owner
from app.schemas.schedule import (
    BusinessHolidayCreate,
    BusinessHolidayRead,
    ScheduleExceptionCreate,
    ScheduleExceptionRead,
)
from app.schemas.staff import (
    BusinessHoursRead,
    BusinessHoursUpsert,
    StaffAvailabilityRead,
    StaffAvailabilityUpsert,
)
from app.services import schedule_service

router = APIRouter()


# --------------------------------------------------------------------------- #
# Business hours
# --------------------------------------------------------------------------- #
@router.get("/hours", response_model=list[BusinessHoursRead])
def get_hours(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[BusinessHoursRead]:
    return [
        BusinessHoursRead.model_validate(h)
        for h in schedule_service.get_business_hours(db, context.business_id)
    ]


@router.put("/hours", response_model=list[BusinessHoursRead])
def put_hours(
    data: BusinessHoursUpsert,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> list[BusinessHoursRead]:
    rows = schedule_service.upsert_business_hours(
        db, context.business, context.user, data
    )
    return [BusinessHoursRead.model_validate(h) for h in rows]


# --------------------------------------------------------------------------- #
# Staff availability
# --------------------------------------------------------------------------- #
@router.get("/staff/{staff_id}/availability", response_model=list[StaffAvailabilityRead])
def get_staff_availability(
    staff_id: uuid.UUID,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[StaffAvailabilityRead]:
    return [
        StaffAvailabilityRead.model_validate(a)
        for a in schedule_service.get_staff_availability(db, staff_id)
    ]


@router.put("/staff/{staff_id}/availability", response_model=list[StaffAvailabilityRead])
def put_staff_availability(
    staff_id: uuid.UUID,
    data: StaffAvailabilityUpsert,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> list[StaffAvailabilityRead]:
    rows = schedule_service.upsert_staff_availability(
        db, context.business, context.user, staff_id, data
    )
    return [StaffAvailabilityRead.model_validate(a) for a in rows]


# --------------------------------------------------------------------------- #
# Holidays
# --------------------------------------------------------------------------- #
@router.get("/holidays", response_model=list[BusinessHolidayRead])
def list_holidays(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[BusinessHolidayRead]:
    return [
        BusinessHolidayRead.model_validate(h)
        for h in schedule_service.list_holidays(db, context.business_id)
    ]


@router.post(
    "/holidays", response_model=BusinessHolidayRead, status_code=status.HTTP_201_CREATED
)
def create_holiday(
    data: BusinessHolidayCreate,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> BusinessHolidayRead:
    holiday = schedule_service.create_holiday(db, context.business, context.user, data)
    return BusinessHolidayRead.model_validate(holiday)


@router.delete("/holidays/{holiday_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_holiday(
    holiday_id: uuid.UUID,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
):
    schedule_service.delete_holiday(db, context.business, context.user, holiday_id)


# --------------------------------------------------------------------------- #
# Schedule exceptions
# --------------------------------------------------------------------------- #
@router.get("/exceptions", response_model=list[ScheduleExceptionRead])
def list_exceptions(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[ScheduleExceptionRead]:
    return [
        ScheduleExceptionRead.model_validate(e)
        for e in schedule_service.list_exceptions(db, context.business_id)
    ]


@router.post(
    "/exceptions",
    response_model=ScheduleExceptionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_exception(
    data: ScheduleExceptionCreate,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> ScheduleExceptionRead:
    exception = schedule_service.create_exception(db, context.business, context.user, data)
    return ScheduleExceptionRead.model_validate(exception)


@router.delete("/exceptions/{exception_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_exception(
    exception_id: uuid.UUID,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
):
    schedule_service.delete_exception(db, context.business, context.user, exception_id)
