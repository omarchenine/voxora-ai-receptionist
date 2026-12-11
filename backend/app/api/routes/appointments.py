"""Appointment and availability endpoints (tenant-scoped)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.tenant import BusinessContext, get_business_context
from app.models.enums import AppointmentStatus
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentRead,
    AppointmentReschedule,
    AppointmentUpdate,
    AvailabilitySlotRead,
)
from app.services import booking_service, catalog_service
from app.services.availability_service import compute_range_slots

router = APIRouter()


@router.get("/availability", response_model=list[AvailabilitySlotRead])
def get_availability(
    service_id: uuid.UUID,
    from_date: date,
    days: int = Query(default=1, ge=1, le=31),
    staff_id: uuid.UUID | None = None,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[AvailabilitySlotRead]:
    service = catalog_service.get_service(db, context.business_id, service_id)
    slots = compute_range_slots(db, context.business, service, from_date, days, staff_id)
    return [
        AvailabilitySlotRead(
            start_at=s.start_at,
            end_at=s.end_at,
            staff_id=s.staff_id,
            staff_name=s.staff_name,
        )
        for s in slots
    ]


@router.get("", response_model=list[AppointmentRead])
def list_appointments(
    start: datetime | None = None,
    end: datetime | None = None,
    staff_id: uuid.UUID | None = None,
    appointment_status: AppointmentStatus | None = Query(default=None, alias="status"),
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[AppointmentRead]:
    appointments = booking_service.list_appointments(
        db,
        context.business_id,
        start=start,
        end=end,
        staff_id=staff_id,
        appointment_status=appointment_status,
    )
    return [
        AppointmentRead.model_validate(row)
        for row in booking_service.resolve_read_fields(db, appointments)
    ]


@router.post("", response_model=AppointmentRead, status_code=status.HTTP_201_CREATED)
def create_appointment(
    data: AppointmentCreate,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> AppointmentRead:
    appointment = booking_service.create_appointment(db, context.business, context.user, data)
    row = booking_service.resolve_read_fields(db, [appointment])[0]
    return AppointmentRead.model_validate(row)


@router.get("/{appointment_id}", response_model=AppointmentRead)
def get_appointment(
    appointment_id: uuid.UUID,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> AppointmentRead:
    appointment = booking_service.get_appointment(db, context.business_id, appointment_id)
    row = booking_service.resolve_read_fields(db, [appointment])[0]
    return AppointmentRead.model_validate(row)


@router.patch("/{appointment_id}", response_model=AppointmentRead)
def update_appointment(
    appointment_id: uuid.UUID,
    data: AppointmentUpdate,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> AppointmentRead:
    appointment = booking_service.update_appointment(
        db, context.business, context.user, appointment_id, data
    )
    row = booking_service.resolve_read_fields(db, [appointment])[0]
    return AppointmentRead.model_validate(row)


@router.post("/{appointment_id}/reschedule", response_model=AppointmentRead)
def reschedule_appointment(
    appointment_id: uuid.UUID,
    data: AppointmentReschedule,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> AppointmentRead:
    appointment = booking_service.reschedule_appointment(
        db, context.business, context.user, appointment_id, data
    )
    row = booking_service.resolve_read_fields(db, [appointment])[0]
    return AppointmentRead.model_validate(row)


@router.post("/{appointment_id}/cancel", response_model=AppointmentRead)
def cancel_appointment(
    appointment_id: uuid.UUID,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> AppointmentRead:
    appointment = booking_service.cancel_appointment(
        db, context.business, context.user, appointment_id
    )
    row = booking_service.resolve_read_fields(db, [appointment])[0]
    return AppointmentRead.model_validate(row)
