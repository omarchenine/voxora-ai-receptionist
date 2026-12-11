"""Business management endpoints (tenant-scoped)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.tenant import BusinessContext, get_business_context, get_current_user, require_owner
from app.models.account import User
from app.models.enums import UserRole
from app.schemas.business import (
    BusinessCreate,
    BusinessMemberCreate,
    BusinessMemberRead,
    BusinessRead,
    BusinessSettingsRead,
    BusinessSettingsUpdate,
    BusinessUpdate,
)
from app.services import business_service
from app.services.audit_service import record_audit

router = APIRouter()


def _read_business(business, role=None) -> BusinessRead:
    return BusinessRead.model_validate(business).model_copy(update={"role": role})


@router.get("", response_model=list[BusinessRead])
def list_businesses(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BusinessRead]:
    return [_read_business(b, role) for b, role in business_service.list_businesses_for_user(db, user)]


@router.post("", response_model=BusinessRead, status_code=status.HTTP_201_CREATED)
def create_business(
    data: BusinessCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessRead:
    business = business_service.create_business(db, user, data)
    return _read_business(business, UserRole.BUSINESS_OWNER)


@router.get("/current", response_model=BusinessRead)
def get_current_business(
    context: BusinessContext = Depends(get_business_context),
) -> BusinessRead:
    return _read_business(context.business, context.role)


@router.patch("/current", response_model=BusinessRead)
def update_current_business(
    data: BusinessUpdate,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> BusinessRead:
    business = business_service.update_business(db, context.business, context.user, data)
    return _read_business(business, context.role)


@router.get("/current/settings", response_model=BusinessSettingsRead)
def get_settings(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> BusinessSettingsRead:
    settings = business_service.get_or_create_settings(db, context.business)
    return BusinessSettingsRead.model_validate(settings)


@router.patch("/current/settings", response_model=BusinessSettingsRead)
def update_settings(
    data: BusinessSettingsUpdate,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> BusinessSettingsRead:
    settings = business_service.get_or_create_settings(db, context.business)
    payload = data.model_dump(exclude_unset=True)
    for field, value in payload.items():
        setattr(settings, field, value)
    record_audit(
        db,
        action="business.settings_updated",
        business_id=context.business_id,
        actor_user_id=context.user.id,
        entity_type="business_settings",
        entity_id=settings.id,
        details={"fields": sorted(payload.keys())},
    )
    db.commit()
    db.refresh(settings)
    return BusinessSettingsRead.model_validate(settings)


@router.get("/current/members", response_model=list[BusinessMemberRead])
def list_members(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> list[BusinessMemberRead]:
    result: list[BusinessMemberRead] = []
    for member, member_user in business_service.list_members(db, context.business):
        item = BusinessMemberRead.model_validate(member)
        item.user_email = member_user.email
        item.user_full_name = member_user.full_name
        result.append(item)
    return result


@router.post(
    "/current/members",
    response_model=BusinessMemberRead,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    data: BusinessMemberCreate,
    context: BusinessContext = Depends(require_owner),
    db: Session = Depends(get_db),
) -> BusinessMemberRead:
    member = business_service.add_member(
        db, context.business, context.user, data.email, data.role
    )
    from app.models.account import User as UserModel

    member_user = db.get(UserModel, member.user_id)
    item = BusinessMemberRead.model_validate(member)
    item.user_email = member_user.email if member_user else None
    item.user_full_name = member_user.full_name if member_user else None
    return item
