"""Service and staff catalogue management (tenant-scoped)."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.account import Business, User
from app.models.scheduling import Service, StaffMember, StaffService
from app.schemas.service import ServiceCreate, ServiceUpdate
from app.schemas.staff import StaffCreate, StaffUpdate
from app.services.audit_service import record_audit


def _not_found(entity: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{entity} not found")


# --------------------------------------------------------------------------- #
# Services
# --------------------------------------------------------------------------- #
def list_services(db: Session, business_id: uuid.UUID) -> list[Service]:
    return list(
        db.execute(
            select(Service)
            .where(Service.business_id == business_id)
            .order_by(Service.name)
        ).scalars()
    )


def get_service(db: Session, business_id: uuid.UUID, service_id: uuid.UUID) -> Service:
    service = db.execute(
        select(Service).where(
            Service.id == service_id, Service.business_id == business_id
        )
    ).scalar_one_or_none()
    if service is None:
        raise _not_found("Service")
    return service


def create_service(
    db: Session, business: Business, actor: User, data: ServiceCreate
) -> Service:
    duplicate = db.execute(
        select(Service.id).where(
            Service.business_id == business.id, Service.name == data.name
        )
    ).scalar_one_or_none()
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A service with this name already exists",
        )
    service = Service(
        business_id=business.id,
        name=data.name,
        description=data.description,
        duration_minutes=data.duration_minutes,
        price=data.price,
        currency=data.currency,
        buffer_before_minutes=data.buffer_before_minutes,
        buffer_after_minutes=data.buffer_after_minutes,
        active=data.active,
    )
    db.add(service)
    db.flush()
    record_audit(
        db,
        action="service.created",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="service",
        entity_id=service.id,
        details={"name": service.name},
    )
    db.commit()
    db.refresh(service)
    return service


def update_service(
    db: Session, business: Business, actor: User, service_id: uuid.UUID, data: ServiceUpdate
) -> Service:
    service = get_service(db, business.id, service_id)
    payload = data.model_dump(exclude_unset=True)
    if "name" in payload and payload["name"] != service.name:
        duplicate = db.execute(
            select(Service.id).where(
                Service.business_id == business.id, Service.name == payload["name"]
            )
        ).scalar_one_or_none()
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A service with this name already exists",
            )
    for field, value in payload.items():
        setattr(service, field, value)
    record_audit(
        db,
        action="service.updated",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="service",
        entity_id=service.id,
        details={"fields": sorted(payload.keys())},
    )
    db.commit()
    db.refresh(service)
    return service


def delete_service(db: Session, business: Business, actor: User, service_id: uuid.UUID) -> None:
    service = get_service(db, business.id, service_id)
    db.delete(service)
    try:
        record_audit(
            db,
            action="service.deleted",
            business_id=business.id,
            actor_user_id=actor.id,
            entity_type="service",
            entity_id=service_id,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This service has appointments and cannot be deleted. Deactivate it instead.",
        ) from None


# --------------------------------------------------------------------------- #
# Staff
# --------------------------------------------------------------------------- #
def staff_service_ids(db: Session, staff_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        db.execute(
            select(StaffService.service_id).where(StaffService.staff_id == staff_id)
        ).scalars()
    )


def list_staff(db: Session, business_id: uuid.UUID) -> list[StaffMember]:
    return list(
        db.execute(
            select(StaffMember)
            .where(StaffMember.business_id == business_id)
            .order_by(StaffMember.name)
        ).scalars()
    )


def get_staff(db: Session, business_id: uuid.UUID, staff_id: uuid.UUID) -> StaffMember:
    staff = db.execute(
        select(StaffMember).where(
            StaffMember.id == staff_id, StaffMember.business_id == business_id
        )
    ).scalar_one_or_none()
    if staff is None:
        raise _not_found("Staff member")
    return staff


def _validate_services(db: Session, business_id: uuid.UUID, service_ids: list[uuid.UUID]) -> None:
    if not service_ids:
        return
    found = set(
        db.execute(
            select(Service.id).where(
                Service.business_id == business_id, Service.id.in_(service_ids)
            )
        ).scalars()
    )
    missing = [str(sid) for sid in service_ids if sid not in found]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown service ids for this business: {', '.join(missing)}",
        )


def _set_staff_services(
    db: Session, business_id: uuid.UUID, staff: StaffMember, service_ids: list[uuid.UUID]
) -> None:
    _validate_services(db, business_id, service_ids)
    db.execute(delete(StaffService).where(StaffService.staff_id == staff.id))
    for service_id in dict.fromkeys(service_ids):
        db.add(StaffService(staff_id=staff.id, service_id=service_id))


def create_staff(
    db: Session, business: Business, actor: User, data: StaffCreate
) -> StaffMember:
    staff = StaffMember(
        business_id=business.id,
        name=data.name,
        email=str(data.email) if data.email else None,
        phone=data.phone,
        title=data.title,
        active=data.active,
    )
    db.add(staff)
    db.flush()
    _set_staff_services(db, business.id, staff, data.service_ids)
    record_audit(
        db,
        action="staff.created",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="staff_member",
        entity_id=staff.id,
        details={"name": staff.name},
    )
    db.commit()
    db.refresh(staff)
    return staff


def update_staff(
    db: Session, business: Business, actor: User, staff_id: uuid.UUID, data: StaffUpdate
) -> StaffMember:
    staff = get_staff(db, business.id, staff_id)
    payload = data.model_dump(exclude_unset=True)
    service_ids = payload.pop("service_ids", None)
    if "email" in payload and payload["email"] is not None:
        payload["email"] = str(payload["email"])
    for field, value in payload.items():
        setattr(staff, field, value)
    if service_ids is not None:
        _set_staff_services(db, business.id, staff, service_ids)
    record_audit(
        db,
        action="staff.updated",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="staff_member",
        entity_id=staff.id,
        details={"fields": sorted(payload.keys())},
    )
    db.commit()
    db.refresh(staff)
    return staff


def delete_staff(db: Session, business: Business, actor: User, staff_id: uuid.UUID) -> None:
    staff = get_staff(db, business.id, staff_id)
    db.delete(staff)
    record_audit(
        db,
        action="staff.deleted",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="staff_member",
        entity_id=staff_id,
    )
    db.commit()
