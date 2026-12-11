"""Business, membership and settings service."""

from __future__ import annotations

import re
import uuid
from datetime import time

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import (
    Business,
    BusinessMember,
    BusinessSettings,
    Organization,
    User,
)
from app.models.enums import BusinessStatus, UserRole
from app.models.scheduling import BusinessHours
from app.schemas.business import BusinessCreate, BusinessUpdate
from app.services.audit_service import record_audit

_SLUG_SANITIZE_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    return _SLUG_SANITIZE_RE.sub("-", value.strip().lower()).strip("-") or "business"


def _unique_business_slug(db: Session, base: str, exclude_id: uuid.UUID | None = None) -> str:
    slug = base
    suffix = 1
    while True:
        stmt = select(Business.id).where(Business.slug == slug)
        if exclude_id is not None:
            stmt = stmt.where(Business.id != exclude_id)
        if db.execute(stmt).scalar_one_or_none() is None:
            return slug
        suffix += 1
        slug = f"{base}-{suffix}"


def ensure_owner_organization(db: Session, user: User) -> Organization:
    """Return the user's primary organization, creating a default if needed."""
    organization = db.execute(
        select(Organization).where(Organization.owner_user_id == user.id).order_by(
            Organization.created_at
        )
    ).scalars().first()
    if organization is not None:
        return organization

    name = f"{user.full_name}'s Organization"
    organization = Organization(
        name=name,
        slug=_unique_business_slug(db, _slugify(name)),
        owner_user_id=user.id,
    )
    db.add(organization)
    db.flush()
    return organization


def default_business_hours(business_id: uuid.UUID) -> list[BusinessHours]:
    """Mon-Fri 09:00-17:00 open, weekend closed."""
    return [
        BusinessHours(
            business_id=business_id,
            weekday=weekday,
            is_closed=weekday >= 5,
            open_time=time(9, 0),
            close_time=time(17, 0),
        )
        for weekday in range(7)
    ]


def create_business(db: Session, user: User, data: BusinessCreate) -> Business:
    slug = data.slug
    if db.execute(select(Business.id).where(Business.slug == slug)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A business with this public URL already exists",
        )

    organization = ensure_owner_organization(db, user)

    business = Business(
        organization_id=organization.id,
        name=data.name.strip(),
        slug=slug,
        description=data.description,
        category=data.category,
        address=data.address,
        timezone=data.timezone,
        phone=data.phone,
        email=str(data.email) if data.email else None,
        website=data.website,
        status=BusinessStatus.DRAFT,
        public_booking_enabled=False,
    )
    db.add(business)
    db.flush()

    db.add(BusinessMember(business_id=business.id, user_id=user.id, role=UserRole.BUSINESS_OWNER))
    db.add(BusinessSettings(business_id=business.id))
    for hours in default_business_hours(business.id):
        db.add(hours)

    record_audit(
        db,
        action="business.created",
        business_id=business.id,
        actor_user_id=user.id,
        entity_type="business",
        entity_id=business.id,
        details={"name": business.name, "slug": business.slug},
    )
    db.commit()
    db.refresh(business)
    return business


def list_businesses_for_user(db: Session, user: User) -> list[tuple[Business, UserRole]]:
    rows = db.execute(
        select(Business, BusinessMember.role)
        .join(BusinessMember, BusinessMember.business_id == Business.id)
        .where(BusinessMember.user_id == user.id)
        .order_by(Business.created_at)
    ).all()
    return [(row[0], row[1]) for row in rows]


def update_business(
    db: Session, business: Business, actor: User, data: BusinessUpdate
) -> Business:
    payload = data.model_dump(exclude_unset=True)
    if "email" in payload and payload["email"] is not None:
        payload["email"] = str(payload["email"])
    for field, value in payload.items():
        setattr(business, field, value)

    record_audit(
        db,
        action="business.updated",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="business",
        entity_id=business.id,
        details={"fields": sorted(payload.keys())},
    )
    db.commit()
    db.refresh(business)
    return business


def get_or_create_settings(db: Session, business: Business) -> BusinessSettings:
    settings = db.execute(
        select(BusinessSettings).where(BusinessSettings.business_id == business.id)
    ).scalar_one_or_none()
    if settings is None:
        settings = BusinessSettings(business_id=business.id)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


def list_members(db: Session, business: Business) -> list[tuple[BusinessMember, User]]:
    rows = db.execute(
        select(BusinessMember, User)
        .join(User, User.id == BusinessMember.user_id)
        .where(BusinessMember.business_id == business.id)
        .order_by(BusinessMember.created_at)
    ).all()
    return [(row[0], row[1]) for row in rows]


def add_member(
    db: Session, business: Business, actor: User, email: str, role: UserRole
) -> BusinessMember:
    user = db.execute(
        select(User).where(User.email == email.lower())
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No VOXORA account exists for that email",
        )

    existing = db.execute(
        select(BusinessMember).where(
            BusinessMember.business_id == business.id,
            BusinessMember.user_id == user.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That user is already a member of this business",
        )

    member = BusinessMember(business_id=business.id, user_id=user.id, role=role)
    db.add(member)
    record_audit(
        db,
        action="business.member_added",
        business_id=business.id,
        actor_user_id=actor.id,
        entity_type="business_member",
        entity_id=user.id,
        details={"email": user.email, "role": role.value},
    )
    db.commit()
    db.refresh(member)
    return member
