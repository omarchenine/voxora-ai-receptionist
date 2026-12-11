"""Appointment booking engine.

Every appointment is created, moved or cancelled through this module. Bookings are
validated against the deterministic availability engine so the AI or a customer can
never double-book a staff member or book outside opening hours.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Business, User
from app.models.customer import Appointment, Customer
from app.models.enums import AppointmentSource, AppointmentStatus
from app.models.scheduling import StaffMember, Service
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentReschedule,
    AppointmentUpdate,
)
from app.services import catalog_service
from app.services.audit_service import record_audit
from app.services.availability_service import (
    business_zone,
    compute_day_slots,
)


def _not_found(entity: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{entity} not found")


# --------------------------------------------------------------------------- #
# Customers
# --------------------------------------------------------------------------- #
def resolve_customer(
    db: Session,
    business_id: uuid.UUID,
    *,
    name: str,
    phone: str | None,
    email: str | None,
) -> Customer:
    """Find an existing customer by phone or email, otherwise create one."""
    customer: Customer | None = None
    if phone:
        customer = db.execute(
            select(Customer).where(
                Customer.business_id == business_id, Customer.phone == phone
            )
        ).scalar_one_or_none()
    if customer is None and email:
        customer = db.execute(
            select(Customer).where(
                Customer.business_id == business_id, Customer.email == email
            )
        ).scalar_one_or_none()

    if customer is None:
        customer = Customer(
            business_id=business_id, name=name, phone=phone, email=email
        )
        db.add(customer)
        db.flush()
    else:
        # Keep the latest known contact details.
        if name and customer.name != name:
            customer.name = name
        if email and not customer.email:
            customer.email = email
        if phone and not customer.phone:
            customer.phone = phone
    return customer


# --------------------------------------------------------------------------- #
# Validation helpers
# --------------------------------------------------------------------------- #
def _assert_within_hours(
    db: Session, business: Business, service: Service, start_at: datetime
) -> tuple[datetime, uuid.UUID | None]:
    """Verify ``start_at`` matches a computed slot; return (end_at, staff_id)."""
    local_day = start_at.astimezone(business_zone(business)).date()
    slots = compute_day_slots(db, business, service, local_day)
    match = next((s for s in slots if s.start_at == start_at), None)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That time is not available. Please choose another slot.",
        )
    return match.end_at, match.staff_id


def _assert_no_conflict(
    db: Session,
    business_id: uuid.UUID,
    staff_id: uuid.UUID | None,
    start_at: datetime,
    end_at: datetime,
    exclude_id: uuid.UUID | None = None,
) -> None:
    """Row-lock overlapping appointments for the staff member to prevent races."""
    stmt = (
        select(Appointment.id)
        .where(
            Appointment.business_id == business_id,
            Appointment.status != AppointmentStatus.CANCELLED,
            Appointment.start_at < end_at,
            Appointment.end_at > start_at,
        )
        .with_for_update()
    )
    stmt = (
        stmt.where(Appointment.staff_id == staff_id)
        if staff_id is not None
        else stmt.where(Appointment.staff_id.is_(None))
    )
    if exclude_id is not None:
        stmt = stmt.where(Appointment.id != exclude_id)
    if db.execute(stmt).first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That slot has just been booked. Please choose another time.",
        )


def _service_or_400(db: Session, business_id: uuid.UUID, service_id: uuid.UUID) -> Service:
    service = catalog_service.get_service(db, business_id, service_id)
    if not service.active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This service is not currently bookable",
        )
    return service


# --------------------------------------------------------------------------- #
# Appointment lifecycle
# --------------------------------------------------------------------------- #
def create_appointment(
    db: Session,
    business: Business,
    actor: User | None,
    data: AppointmentCreate,
    source: AppointmentSource = AppointmentSource.WEB_MANUAL,
) -> Appointment:
    service = _service_or_400(db, business.id, data.service_id)
    start_at = data.start_at
    if start_at.tzinfo is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_at must include a timezone offset",
        )
    start_at = start_at.astimezone(timezone.utc)

    end_at, staff_id = _assert_within_hours(db, business, service, start_at)
    if data.staff_id is not None:
        if staff_id != data.staff_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The selected staff member is not available at that time.",
            )
    _assert_no_conflict(db, business.id, staff_id, start_at, end_at)

    customer = resolve_customer(
        db,
        business.id,
        name=data.customer_name,
        phone=data.customer_phone,
        email=str(data.customer_email) if data.customer_email else None,
    )

    appointment = Appointment(
        business_id=business.id,
        customer_id=customer.id,
        service_id=service.id,
        staff_id=staff_id,
        start_at=start_at,
        end_at=end_at,
        status=AppointmentStatus.CONFIRMED,
        notes=data.notes,
        source=source,
    )
    db.add(appointment)
    db.flush()
    record_audit(
        db,
        action="appointment.created",
        business_id=business.id,
        actor_user_id=actor.id if actor else None,
        entity_type="appointment",
        entity_id=appointment.id,
        details={"start_at": start_at.isoformat(), "source": source.value},
    )
    db.commit()
    db.refresh(appointment)
    return appointment


def get_appointment(
    db: Session, business_id: uuid.UUID, appointment_id: uuid.UUID
) -> Appointment:
    appointment = db.execute(
        select(Appointment).where(
            Appointment.id == appointment_id, Appointment.business_id == business_id
        )
    ).scalar_one_or_none()
    if appointment is None:
        raise _not_found("Appointment")
    return appointment


def list_appointments(
    db: Session,
    business_id: uuid.UUID,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    staff_id: uuid.UUID | None = None,
    appointment_status: AppointmentStatus | None = None,
) -> list[Appointment]:
    stmt = select(Appointment).where(Appointment.business_id == business_id)
    if start is not None:
        stmt = stmt.where(Appointment.end_at >= start)
    if end is not None:
        stmt = stmt.where(Appointment.start_at <= end)
    if staff_id is not None:
        stmt = stmt.where(Appointment.staff_id == staff_id)
    if appointment_status is not None:
        stmt = stmt.where(Appointment.status == appointment_status)
    return list(
        db.execute(stmt.order_by(Appointment.start_at)).scalars()
    )


def update_appointment(
    db: Session,
    business: Business,
    actor: User | None,
    appointment_id: uuid.UUID,
    data: AppointmentUpdate,
) -> Appointment:
    appointment = get_appointment(db, business.id, appointment_id)
    payload = data.model_dump(exclude_unset=True)
    for field, value in payload.items():
        setattr(appointment, field, value)
    record_audit(
        db,
        action="appointment.updated",
        business_id=business.id,
        actor_user_id=actor.id if actor else None,
        entity_type="appointment",
        entity_id=appointment.id,
        details={"fields": sorted(payload.keys())},
    )
    db.commit()
    db.refresh(appointment)
    return appointment


def reschedule_appointment(
    db: Session,
    business: Business,
    actor: User | None,
    appointment_id: uuid.UUID,
    data: AppointmentReschedule,
) -> Appointment:
    appointment = get_appointment(db, business.id, appointment_id)
    if appointment.status in (AppointmentStatus.CANCELLED, AppointmentStatus.COMPLETED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cancelled or completed appointments cannot be rescheduled",
        )
    service = _service_or_400(db, business.id, appointment.service_id)
    start_at = data.start_at
    if start_at.tzinfo is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_at must include a timezone offset",
        )
    start_at = start_at.astimezone(timezone.utc)
    end_at, staff_id = _assert_within_hours(db, business, service, start_at)
    if data.staff_id is not None:
        if staff_id != data.staff_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The selected staff member is not available at that time.",
            )
    _assert_no_conflict(
        db, business.id, staff_id, start_at, end_at, exclude_id=appointment.id
    )
    appointment.start_at = start_at
    appointment.end_at = end_at
    appointment.staff_id = staff_id
    appointment.status = AppointmentStatus.CONFIRMED
    record_audit(
        db,
        action="appointment.rescheduled",
        business_id=business.id,
        actor_user_id=actor.id if actor else None,
        entity_type="appointment",
        entity_id=appointment.id,
        details={"start_at": start_at.isoformat()},
    )
    db.commit()
    db.refresh(appointment)
    return appointment


def cancel_appointment(
    db: Session,
    business: Business,
    actor: User | None,
    appointment_id: uuid.UUID,
) -> Appointment:
    appointment = get_appointment(db, business.id, appointment_id)
    if appointment.status == AppointmentStatus.CANCELLED:
        return appointment
    appointment.status = AppointmentStatus.CANCELLED
    record_audit(
        db,
        action="appointment.cancelled",
        business_id=business.id,
        actor_user_id=actor.id if actor else None,
        entity_type="appointment",
        entity_id=appointment.id,
    )
    db.commit()
    db.refresh(appointment)
    return appointment


# --------------------------------------------------------------------------- #
# Resolved reads (join names for API responses)
# --------------------------------------------------------------------------- #
def resolve_read_fields(
    db: Session, appointments: list[Appointment]
) -> list[dict]:
    """Return dicts with convenience fields (customer/service/staff names)."""
    if not appointments:
        return []
    customer_ids = {a.customer_id for a in appointments if a.customer_id}
    service_ids = {a.service_id for a in appointments}
    staff_ids = {a.staff_id for a in appointments if a.staff_id}

    customers = {
        c.id: c
        for c in db.execute(select(Customer).where(Customer.id.in_(customer_ids))).scalars()
    } if customer_ids else {}
    services = {
        s.id: s
        for s in db.execute(select(Service).where(Service.id.in_(service_ids))).scalars()
    }
    from app.models.scheduling import StaffMember

    staff = {
        m.id: m
        for m in db.execute(select(StaffMember).where(StaffMember.id.in_(staff_ids))).scalars()
    } if staff_ids else {}

    out: list[dict] = []
    for a in appointments:
        customer = customers.get(a.customer_id) if a.customer_id else None
        service = services.get(a.service_id)
        member = staff.get(a.staff_id) if a.staff_id else None
        out.append(
            {
                "id": a.id,
                "business_id": a.business_id,
                "customer_id": a.customer_id,
                "service_id": a.service_id,
                "staff_id": a.staff_id,
                "start_at": a.start_at,
                "end_at": a.end_at,
                "status": a.status,
                "source": a.source,
                "notes": a.notes,
                "created_at": a.created_at,
                "customer_name": customer.name if customer else None,
                "customer_phone": customer.phone if customer else None,
                "customer_email": customer.email if customer else None,
                "service_name": service.name if service else None,
                "staff_name": member.name if member else None,
            }
        )
    return out
