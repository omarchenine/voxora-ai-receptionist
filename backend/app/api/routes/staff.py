"""Staff management endpoints (tenant-scoped)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.tenant import BusinessContext, get_business_context, require_owner
from app.models.scheduling import StaffMember
from app.schemas.staff import StaffCreate, StaffRead, StaffUpdate
from app.services import catalog_service

router = APIRouter()


def _read_staff(db: Session, staff: StaffMember) -> StaffRead:
    return StaffRead.model_validate(staff).model_copy(
        update={"service_ids": catalog_service.staff_service_ids(db, staff.id)}
    )


@router.get("", response_model=list[StaffRead])
def list_staff(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[StaffRead]:
    return [_read_staff(db, s) for s in catalog_service.list_staff(db, context.business_id)]


@router.post("", response_model=StaffRead, status_code=status.HTTP_201_CREATED)
def create_staff(
    data: StaffCreate,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> StaffRead:
    staff = catalog_service.create_staff(db, context.business, context.user, data)
    return _read_staff(db, staff)


@router.get("/{staff_id}", response_model=StaffRead)
def get_staff(
    staff_id: uuid.UUID,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> StaffRead:
    staff = catalog_service.get_staff(db, context.business_id, staff_id)
    return _read_staff(db, staff)


@router.patch("/{staff_id}", response_model=StaffRead)
def update_staff(
    staff_id: uuid.UUID,
    data: StaffUpdate,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> StaffRead:
    staff = catalog_service.update_staff(
        db, context.business, context.user, staff_id, data
    )
    return _read_staff(db, staff)


@router.delete("/{staff_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_staff(
    staff_id: uuid.UUID,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
):
    catalog_service.delete_staff(db, context.business, context.user, staff_id)
