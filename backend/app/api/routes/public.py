"""Public, unauthenticated booking endpoints (resolved by business slug)."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.account import Business, BusinessSettings
from app.models.customer import Appointment
from app.models.enums import AppointmentSource, AppointmentStatus
from app.models.scheduling import Service, StaffMember
from app.schemas.public import (
    PublicAppointmentRead,
    PublicAvailabilitySlot,
    PublicBookingCreate,
    PublicBusinessRead,
    PublicServiceRead,
    PublicStaffRead,
)
from app.services import booking_service
from app.services.availability_service import compute_range_slots

router = APIRouter()


def get_public_business(slug: str, db: Session = Depends(get_db)) -> Business:
    business = db.execute(select(Business).where(Business.slug == slug)).scalar_one_or_none()
    if business is None or not business.public_booking_enabled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This booking page is not available.",
        )
    return business


def _receptionist(db: Session, business: Business) -> tuple[str, str | None]:
    settings = db.execute(
        select(BusinessSettings).where(BusinessSettings.business_id == business.id)
    ).scalar_one_or_none()
    if settings is None:
        return "Ava", None
    return settings.receptionist_name, settings.greeting


@router.get("/businesses/{slug}", response_model=PublicBusinessRead)
def get_business(
    business: Business = Depends(get_public_business),
    db: Session = Depends(get_db),
) -> PublicBusinessRead:
    name, greeting = _receptionist(db, business)
    return PublicBusinessRead(
        name=business.name,
        slug=business.slug,
        description=business.description,
        category=business.category,
        address=business.address,
        timezone=business.timezone,
        phone=business.phone,
        email=business.email,
        website=business.website,
        logo=business.logo,
        receptionist_name=name,
        greeting=greeting,
    )


@router.get("/businesses/{slug}/services", response_model=list[PublicServiceRead])
def list_services(
    business: Business = Depends(get_public_business),
    db: Session = Depends(get_db),
) -> list[PublicServiceRead]:
    services = db.execute(
        select(Service)
        .where(Service.business_id == business.id, Service.active.is_(True))
        .order_by(Service.name)
    ).scalars()
    return [
        PublicServiceRead(
            id=s.id,
            name=s.name,
            description=s.description,
            duration_minutes=s.duration_minutes,
            price=float(s.price),
            currency=s.currency,
        )
        for s in services
    ]


@router.get("/businesses/{slug}/staff", response_model=list[PublicStaffRead])
def list_staff(
    business: Business = Depends(get_public_business),
    db: Session = Depends(get_db),
) -> list[PublicStaffRead]:
    staff = db.execute(
        select(StaffMember)
        .where(StaffMember.business_id == business.id, StaffMember.active.is_(True))
        .order_by(StaffMember.name)
    ).scalars()
    return [PublicStaffRead(id=m.id, name=m.name, title=m.title) for m in staff]


@router.get("/businesses/{slug}/availability", response_model=list[PublicAvailabilitySlot])
def get_availability(
    service_id: uuid.UUID,
    from_date: date,
    days: int = Query(default=1, ge=1, le=31),
    staff_id: uuid.UUID | None = None,
    business: Business = Depends(get_public_business),
    db: Session = Depends(get_db),
) -> list[PublicAvailabilitySlot]:
    service = db.execute(
        select(Service).where(
            Service.id == service_id,
            Service.business_id == business.id,
            Service.active.is_(True),
        )
    ).scalar_one_or_none()
    if service is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service not found")
    slots = compute_range_slots(db, business, service, from_date, days, staff_id)
    return [
        PublicAvailabilitySlot(
            start_at=s.start_at,
            end_at=s.end_at,
            staff_id=s.staff_id,
            staff_name=s.staff_name,
        )
        for s in slots
    ]


@router.post(
    "/businesses/{slug}/appointments",
    response_model=PublicAppointmentRead,
    status_code=status.HTTP_201_CREATED,
)
def book_appointment(
    data: PublicBookingCreate,
    business: Business = Depends(get_public_business),
    db: Session = Depends(get_db),
) -> PublicAppointmentRead:
    from app.schemas.appointment import AppointmentCreate

    appointment = booking_service.create_appointment(
        db,
        business,
        None,
        AppointmentCreate(**data.model_dump()),
        source=AppointmentSource.PUBLIC_BOOKING,
    )
    row = booking_service.resolve_read_fields(db, [appointment])[0]
    return PublicAppointmentRead.model_validate(row)


@router.get("/appointments/{appointment_id}", response_model=PublicAppointmentRead)
def lookup_appointment(
    appointment_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> PublicAppointmentRead:
    appointment = db.execute(
        select(Appointment).where(Appointment.id == appointment_id)
    ).scalar_one_or_none()
    if appointment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")
    row = booking_service.resolve_read_fields(db, [appointment])[0]
    return PublicAppointmentRead.model_validate(row)


@router.post("/appointments/{appointment_id}/cancel", response_model=PublicAppointmentRead)
def cancel_appointment(
    appointment_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> PublicAppointmentRead:
    appointment = db.execute(
        select(Appointment).where(Appointment.id == appointment_id)
    ).scalar_one_or_none()
    if appointment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")
    business = db.get(Business, appointment.business_id)
    appointment = booking_service.cancel_appointment(db, business, None, appointment_id)
    row = booking_service.resolve_read_fields(db, [appointment])[0]
    return PublicAppointmentRead.model_validate(row)
