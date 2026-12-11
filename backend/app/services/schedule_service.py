"""Business hours, staff availability, holidays and schedule exceptions."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.account import Business, User
from app.models.scheduling import (
    BusinessHoliday,
    BusinessHours,
    ScheduleException,
    StaffMember,
)
from app.schemas.schedule import BusinessHolidayCreate, ScheduleExceptionCreate
from app.schemas.staff import BusinessHoursUpsert, StaffAvailabilityUpsert
from app.models.scheduling import StaffAvailability
from app.services.audit_service import record_audit
from app.services.catalog_service import get_staff


# --------------------------------------------------------------------------- #
# Business hours
# --------------------------------------------------------------------------- #
def get_business_hours(db: Session, business_id: uuid.UUID) -> list[BusinessHours]:
    return list(
        db.execute(
            select(BusinessHours)
            .where(BusinessHours.business_id == business_id)
            .order_by(BusinessHours.weekday)
        ).scalars()
    )


def upsert_business_hours(
    db: Session, business: Business, actor: User, data: BusinessHoursUpsert
) -> list[BusinessHours]:
    seen: set[int] = set()
    for slot in data.slots:
        if slot.weekday in seen:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Duplicate weekday {slot.weekday} in hours payload",
            )
        seen.add(slot.weekday)
        if not slot.is_closed and slot.open_time >= slot.close_time:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Open time must be before close time on weekday {slot.weekday}",
            )

    db.execute(delete(BusinessHours).where(BusinessHours.business_id == business.id))
    rows: list[BusinessHours] = []
    for slot in data.slots:
        row = BusinessHours(
            business_id=business.id,
            weekday=slot.weekday,
            is_closed=slot.is_closed,
            open_time=slot.open_time,
            close_time=slot.close_time,
        )
        db.add(row)
        rows.append(row)

    record_audit(
        db,
        action="schedule.hours_updated",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="business_hours",
        details={"weekdays": sorted(seen)},
    )
    db.commit()
    for row in rows:
        db.refresh(row)
    return sorted(rows, key=lambda r: r.weekday)


# --------------------------------------------------------------------------- #
# Staff availability
# --------------------------------------------------------------------------- #
def get_staff_availability(db: Session, staff_id: uuid.UUID) -> list[StaffAvailability]:
    return list(
        db.execute(
            select(StaffAvailability)
            .where(StaffAvailability.staff_id == staff_id)
            .order_by(StaffAvailability.weekday, StaffAvailability.start_time)
        ).scalars()
    )


def upsert_staff_availability(
    db: Session,
    business: Business,
    actor: User,
    staff_id: uuid.UUID,
    data: StaffAvailabilityUpsert,
) -> list[StaffAvailability]:
    staff = get_staff(db, business.id, staff_id)
    for slot in data.slots:
        if slot.is_available and slot.start_time >= slot.end_time:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Start time must be before end time on weekday {slot.weekday}",
            )

    db.execute(delete(StaffAvailability).where(StaffAvailability.staff_id == staff.id))
    rows: list[StaffAvailability] = []
    for slot in data.slots:
        row = StaffAvailability(
            staff_id=staff.id,
            weekday=slot.weekday,
            start_time=slot.start_time,
            end_time=slot.end_time,
            is_available=slot.is_available,
        )
        db.add(row)
        rows.append(row)

    record_audit(
        db,
        action="schedule.availability_updated",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="staff_availability",
        entity_id=staff.id,
    )
    db.commit()
    for row in rows:
        db.refresh(row)
    return rows


# --------------------------------------------------------------------------- #
# Holidays
# --------------------------------------------------------------------------- #
def list_holidays(db: Session, business_id: uuid.UUID) -> list[BusinessHoliday]:
    return list(
        db.execute(
            select(BusinessHoliday)
            .where(BusinessHoliday.business_id == business_id)
            .order_by(BusinessHoliday.holiday_date)
        ).scalars()
    )


def create_holiday(
    db: Session, business: Business, actor: User, data: BusinessHolidayCreate
) -> BusinessHoliday:
    existing = db.execute(
        select(BusinessHoliday).where(
            BusinessHoliday.business_id == business.id,
            BusinessHoliday.holiday_date == data.holiday_date,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A holiday already exists on that date",
        )
    holiday = BusinessHoliday(
        business_id=business.id, holiday_date=data.holiday_date, name=data.name
    )
    db.add(holiday)
    record_audit(
        db,
        action="schedule.holiday_created",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="business_holiday",
        entity_id=holiday.id,
        details={"date": str(data.holiday_date)},
    )
    db.commit()
    db.refresh(holiday)
    return holiday


def delete_holiday(
    db: Session, business: Business, actor: User, holiday_id: uuid.UUID
) -> None:
    holiday = db.execute(
        select(BusinessHoliday).where(
            BusinessHoliday.id == holiday_id, BusinessHoliday.business_id == business.id
        )
    ).scalar_one_or_none()
    if holiday is None:
        raise HTTPException(status_code=404, detail="Holiday not found")
    db.delete(holiday)
    record_audit(
        db,
        action="schedule.holiday_deleted",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="business_holiday",
        entity_id=holiday_id,
    )
    db.commit()


# --------------------------------------------------------------------------- #
# Schedule exceptions
# --------------------------------------------------------------------------- #
def list_exceptions(db: Session, business_id: uuid.UUID) -> list[ScheduleException]:
    return list(
        db.execute(
            select(ScheduleException)
            .where(ScheduleException.business_id == business_id)
            .order_by(ScheduleException.exception_date)
        ).scalars()
    )


def create_exception(
    db: Session, business: Business, actor: User, data: ScheduleExceptionCreate
) -> ScheduleException:
    if data.staff_id is not None:
        get_staff(db, business.id, data.staff_id)
    exception = ScheduleException(
        business_id=business.id,
        staff_id=data.staff_id,
        exception_date=data.exception_date,
        is_closed=data.is_closed,
        start_time=data.start_time,
        end_time=data.end_time,
        reason=data.reason,
    )
    db.add(exception)
    record_audit(
        db,
        action="schedule.exception_created",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="schedule_exception",
        entity_id=exception.id,
        details={"date": str(data.exception_date), "is_closed": data.is_closed},
    )
    db.commit()
    db.refresh(exception)
    return exception


def delete_exception(
    db: Session, business: Business, actor: User, exception_id: uuid.UUID
) -> None:
    exception = db.execute(
        select(ScheduleException).where(
            ScheduleException.id == exception_id,
            ScheduleException.business_id == business.id,
        )
    ).scalar_one_or_none()
    if exception is None:
        raise HTTPException(status_code=404, detail="Schedule exception not found")
    db.delete(exception)
    record_audit(
        db,
        action="schedule.exception_deleted",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="schedule_exception",
        entity_id=exception_id,
    )
    db.commit()
