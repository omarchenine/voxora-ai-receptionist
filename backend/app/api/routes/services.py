"""Service catalogue endpoints (tenant-scoped)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.tenant import BusinessContext, get_business_context, require_owner
from app.schemas.service import ServiceCreate, ServiceRead, ServiceUpdate
from app.services import catalog_service

router = APIRouter()


@router.get("", response_model=list[ServiceRead])
def list_services(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[ServiceRead]:
    return [
        ServiceRead.model_validate(s)
        for s in catalog_service.list_services(db, context.business_id)
    ]


@router.post("", response_model=ServiceRead, status_code=status.HTTP_201_CREATED)
def create_service(
    data: ServiceCreate,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> ServiceRead:
    service = catalog_service.create_service(db, context.business, context.user, data)
    return ServiceRead.model_validate(service)


@router.get("/{service_id}", response_model=ServiceRead)
def get_service(
    service_id: uuid.UUID,
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> ServiceRead:
    service = catalog_service.get_service(db, context.business_id, service_id)
    return ServiceRead.model_validate(service)


@router.patch("/{service_id}", response_model=ServiceRead)
def update_service(
    service_id: uuid.UUID,
    data: ServiceUpdate,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> ServiceRead:
    service = catalog_service.update_service(
        db, context.business, context.user, service_id, data
    )
    return ServiceRead.model_validate(service)


@router.delete("/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_service(
    service_id: uuid.UUID,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
):
    catalog_service.delete_service(db, context.business, context.user, service_id)
