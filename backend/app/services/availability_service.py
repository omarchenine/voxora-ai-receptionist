"""Deterministic availability calculation.

The AI receptionist and the public booking page never invent availability: every
offerable time slot is produced here from stored business rules (business hours,
staff availability, holidays, schedule exceptions, notice/advance windows and the
slot interval) minus existing appointments (including their service buffers).

All times are stored in UTC; business hours are expressed in the business's local
timezone and converted here.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Business, BusinessSettings
from app.models.customer import Appointment
from app.models.enums import AppointmentStatus
from app.models.scheduling import (
    BusinessHoliday,
    BusinessHours,
    ScheduleException,
    Service,
    StaffAvailability,
    StaffMember,
    StaffService,
)
from app.services.business_service import get_or_create_settings

UTC = timezone.utc


@dataclass
class Slot:
    start_at: datetime
    end_at: datetime
    staff_id: uuid.UUID | None
    staff_name: str | None


# --------------------------------------------------------------------------- #
# Timezone helpers
# --------------------------------------------------------------------------- #
def business_zone(business: Business) -> ZoneInfo:
    try:
        return ZoneInfo(business.timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def to_local(business: Business, value: datetime) -> datetime:
    """Convert an aware UTC datetime to the business's local timezone."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(business_zone(business))


def local_datetime(business: Business, day: date, at: time) -> datetime:
    """Build an aware UTC datetime from a local date + time."""
    return datetime.combine(day, at, tzinfo=business_zone(business)).astimezone(UTC)


def _overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


# --------------------------------------------------------------------------- #
# Rule lookups
# --------------------------------------------------------------------------- #
def _business_windows(
    db: Session, business_id: uuid.UUID, day: date
) -> list[tuple[time, time]]:
    """Business-wide open windows (local times) for a date. Empty = closed."""
    holiday = db.execute(
        select(BusinessHoliday.id).where(
            BusinessHoliday.business_id == business_id,
            BusinessHoliday.holiday_date == day,
        )
    ).scalar_one_or_none()
    if holiday is not None:
        return []

    exceptions = list(
        db.execute(
            select(ScheduleException).where(
                ScheduleException.business_id == business_id,
                ScheduleException.exception_date == day,
                ScheduleException.staff_id.is_(None),
            )
        ).scalars()
    )
    if exceptions:
        if any(e.is_closed for e in exceptions):
            return []
        windows = [
            (e.start_time, e.end_time)
            for e in exceptions
            if e.start_time is not None and e.end_time is not None
        ]
        if windows:
            return windows

    hours = db.execute(
        select(BusinessHours).where(
            BusinessHours.business_id == business_id,
            BusinessHours.weekday == day.weekday(),
        )
    ).scalar_one_or_none()
    if hours is None or hours.is_closed:
        return []
    return [(hours.open_time, hours.close_time)]


def _staff_windows(
    db: Session, staff: StaffMember, day: date
) -> list[tuple[time, time]] | None:
    """Staff working windows for a date, or ``None`` when the staff has no
    availability configured at all (meaning: follow the business hours)."""
    exceptions = list(
        db.execute(
            select(ScheduleException).where(
                ScheduleException.staff_id == staff.id,
                ScheduleException.exception_date == day,
            )
        ).scalars()
    )
    if exceptions:
        if any(e.is_closed for e in exceptions):
            return []
        windows = [
            (e.start_time, e.end_time)
            for e in exceptions
            if e.start_time is not None and e.end_time is not None
        ]
        if windows:
            return windows

    has_any = db.execute(
        select(StaffAvailability.id).where(StaffAvailability.staff_id == staff.id).limit(1)
    ).scalar_one_or_none()
    if has_any is None:
        return None  # no weekly availability configured -> inherit business hours

    rows = list(
        db.execute(
            select(StaffAvailability).where(
                StaffAvailability.staff_id == staff.id,
                StaffAvailability.weekday == day.weekday(),
                StaffAvailability.is_available.is_(True),
            )
        ).scalars()
    )
    return [(r.start_time, r.end_time) for r in rows]


def _intersect(
    a: list[tuple[time, time]], b: list[tuple[time, time]]
) -> list[tuple[time, time]]:
    out: list[tuple[time, time]] = []
    for a0, a1 in a:
        for b0, b1 in b:
            start = max(a0, b0)
            end = min(a1, b1)
            if start < end:
                out.append((start, end))
    return out


def _candidate_staff(
    db: Session, business_id: uuid.UUID, service_id: uuid.UUID, staff_id: uuid.UUID | None
) -> list[StaffMember]:
    if staff_id is not None:
        staff = db.execute(
            select(StaffMember).where(
                StaffMember.id == staff_id,
                StaffMember.business_id == business_id,
                StaffMember.active.is_(True),
            )
        ).scalar_one_or_none()
        return [staff] if staff is not None else []
    return list(
        db.execute(
            select(StaffMember)
            .join(StaffService, StaffService.staff_id == StaffMember.id)
            .where(
                StaffMember.business_id == business_id,
                StaffMember.active.is_(True),
                StaffService.service_id == service_id,
            )
            .order_by(StaffMember.name)
        ).scalars()
    )


def _occupied_intervals(
    db: Session, business_id: uuid.UUID, window_start: datetime, window_end: datetime
) -> dict[uuid.UUID | None, list[tuple[datetime, datetime]]]:
    rows = db.execute(
        select(Appointment, Service)
        .join(Service, Service.id == Appointment.service_id)
        .where(
            Appointment.business_id == business_id,
            Appointment.status != AppointmentStatus.CANCELLED,
            Appointment.start_at < window_end,
            Appointment.end_at > window_start,
        )
    ).all()
    result: dict[uuid.UUID | None, list[tuple[datetime, datetime]]] = {}
    for appointment, service in rows:
        before = timedelta(minutes=service.buffer_before_minutes)
        after = timedelta(minutes=service.buffer_after_minutes)
        result.setdefault(appointment.staff_id, []).append(
            (appointment.start_at - before, appointment.end_at + after)
        )
    return result


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def compute_day_slots(
    db: Session,
    business: Business,
    service: Service,
    target_date: date,
    staff_id: uuid.UUID | None = None,
) -> list[Slot]:
    """Return bookable slots (UTC) for a service on a local calendar date."""
    settings: BusinessSettings = get_or_create_settings(db, business)
    windows_business = _business_windows(db, business.id, target_date)
    if not windows_business:
        return []

    candidates = _candidate_staff(db, business.id, service.id, staff_id)
    if staff_id is None and not candidates:
        candidates = [None]  # business has no staff -> business-wide booking

    now = datetime.now(UTC)
    min_start = now + timedelta(minutes=settings.min_notice_minutes)
    max_start = now + timedelta(days=settings.max_advance_days)

    day_start = local_datetime(business, target_date, time(0, 0))
    day_end = day_start + timedelta(days=1)
    occupied = _occupied_intervals(
        db, business.id, day_start - timedelta(days=1), day_end + timedelta(days=1)
    )

    duration = timedelta(minutes=service.duration_minutes)
    before = timedelta(minutes=service.buffer_before_minutes)
    after = timedelta(minutes=service.buffer_after_minutes)
    interval = timedelta(minutes=settings.slot_interval_minutes)

    slots: list[Slot] = []
    for staff in candidates:
        if staff is None:
            windows = list(windows_business)
            key: uuid.UUID | None = None
            name: str | None = None
        else:
            staff_windows = _staff_windows(db, staff, target_date)
            windows = (
                list(windows_business)
                if staff_windows is None
                else _intersect(windows_business, staff_windows)
            )
            key = staff.id
            name = staff.name

        busy = occupied.get(key, [])
        for win_start, win_end in windows:
            window_start_dt = local_datetime(business, target_date, win_start)
            window_end_dt = local_datetime(business, target_date, win_end)
            cursor = window_start_dt
            while cursor + duration <= window_end_dt:
                slot_end = cursor + duration
                if cursor < min_start or cursor > max_start:
                    cursor += interval
                    continue
                occ_start = cursor - before
                occ_end = slot_end + after
                if any(_overlaps(occ_start, occ_end, b0, b1) for b0, b1 in busy):
                    cursor += interval
                    continue
                slots.append(
                    Slot(start_at=cursor, end_at=slot_end, staff_id=key, staff_name=name)
                )
                cursor += interval

    slots.sort(key=lambda s: (s.start_at, str(s.staff_id or "")))
    return slots


def compute_range_slots(
    db: Session,
    business: Business,
    service: Service,
    from_date: date,
    days: int,
    staff_id: uuid.UUID | None = None,
) -> list[Slot]:
    out: list[Slot] = []
    for offset in range(days):
        out.extend(
            compute_day_slots(db, business, service, from_date + timedelta(days=offset), staff_id)
        )
    return out
