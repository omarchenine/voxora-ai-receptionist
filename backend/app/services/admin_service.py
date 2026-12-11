"""Platform administration and business analytics service."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.account import Business, BusinessMember, User
from app.models.audit import AuditLog
from app.models.conversation import Conversation
from app.models.customer import Customer, Appointment
from app.models.enums import BusinessStatus, UserRole
from app.services.audit_service import record_audit


def get_platform_metrics(db: Session) -> dict[str, int]:
    total_users = db.execute(select(func.count(User.id))).scalar() or 0
    total_businesses = db.execute(select(func.count(Business.id))).scalar() or 0
    total_appointments = db.execute(select(func.count(Appointment.id))).scalar() or 0
    total_conversations = db.execute(select(func.count(Conversation.id))).scalar() or 0
    active_businesses = db.execute(
        select(func.count(Business.id)).where(Business.status == BusinessStatus.ACTIVE)
    ).scalar() or 0
    suspended_businesses = db.execute(
        select(func.count(Business.id)).where(Business.status == BusinessStatus.SUSPENDED)
    ).scalar() or 0

    return {
        "total_users": total_users,
        "total_businesses": total_businesses,
        "total_appointments": total_appointments,
        "total_conversations": total_conversations,
        "active_businesses": active_businesses,
        "suspended_businesses": suspended_businesses,
    }


def list_admin_businesses(db: Session, *, search: str | None = None) -> list[dict[str, Any]]:
    stmt = select(Business).order_by(Business.created_at.desc())
    if search:
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Business.name).like(pattern) | func.lower(Business.slug).like(pattern)
        )
    businesses = list(db.execute(stmt).scalars().all())
    if not businesses:
        return []

    b_ids = [b.id for b in businesses]

    # Counts
    app_counts = dict(
        db.execute(
            select(Appointment.business_id, func.count(Appointment.id))
            .where(Appointment.business_id.in_(b_ids))
            .group_by(Appointment.business_id)
        ).all()
    )

    conv_counts = dict(
        db.execute(
            select(Conversation.business_id, func.count(Conversation.id))
            .where(Conversation.business_id.in_(b_ids))
            .group_by(Conversation.business_id)
        ).all()
    )

    # Owners
    owner_rows = db.execute(
        select(BusinessMember.business_id, User.email, User.full_name)
        .join(User, User.id == BusinessMember.user_id)
        .where(
            BusinessMember.business_id.in_(b_ids),
            BusinessMember.role == UserRole.BUSINESS_OWNER,
        )
    ).all()
    owners = {row[0]: (row[1], row[2]) for row in owner_rows}

    res = []
    for b in businesses:
        owner_info = owners.get(b.id, (None, None))
        res.append(
            {
                "id": b.id,
                "name": b.name,
                "slug": b.slug,
                "category": b.category,
                "timezone": b.timezone,
                "public_booking_enabled": b.public_booking_enabled,
                "status": b.status,
                "created_at": b.created_at,
                "owner_email": owner_info[0],
                "owner_name": owner_info[1],
                "appointment_count": app_counts.get(b.id, 0),
                "conversation_count": conv_counts.get(b.id, 0),
            }
        )
    return res


def update_business_status(
    db: Session, admin_user: User, business_id: uuid.UUID, new_status: BusinessStatus
) -> Business:
    business = db.get(Business, business_id)
    if not business:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    
    old_status = business.status
    business.status = new_status
    record_audit(
        db,
        action="admin.business_status_updated",
        business_id=business.id,
        actor_user_id=admin_user.id,
        entity_type="business",
        entity_id=business.id,
        details={"old_status": old_status.value, "new_status": new_status.value},
    )
    db.commit()
    db.refresh(business)
    return business


def list_admin_users(db: Session, *, search: str | None = None) -> list[dict[str, Any]]:
    stmt = select(User).order_by(User.created_at.desc())
    if search:
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(User.email).like(pattern) | func.lower(User.full_name).like(pattern)
        )
    users = list(db.execute(stmt).scalars().all())
    if not users:
        return []

    u_ids = [u.id for u in users]
    b_counts = dict(
        db.execute(
            select(BusinessMember.user_id, func.count(BusinessMember.business_id))
            .where(BusinessMember.user_id.in_(u_ids))
            .group_by(BusinessMember.user_id)
        ).all()
    )

    res = []
    for u in users:
        res.append(
            {
                "id": u.id,
                "email": u.email,
                "full_name": u.full_name,
                "is_active": u.is_active,
                "is_platform_admin": u.is_platform_admin,
                "created_at": u.created_at,
                "business_count": b_counts.get(u.id, 0),
            }
        )
    return res


def list_audit_logs(
    db: Session, *, business_id: uuid.UUID | None = None, limit: int = 100
) -> list[AuditLog]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if business_id:
        stmt = stmt.where(AuditLog.business_id == business_id)
    return list(db.execute(stmt).scalars().all())


def get_business_analytics(db: Session, business_id: uuid.UUID) -> dict[str, Any]:
    # Total appointments by status
    app_rows = db.execute(
        select(Appointment.status, func.count(Appointment.id))
        .where(Appointment.business_id == business_id)
        .group_by(Appointment.status)
    ).all()
    status_counts = {r[0].value if hasattr(r[0], "value") else str(r[0]): r[1] for r in app_rows}

    total_appointments = sum(status_counts.values())
    confirmed_appointments = status_counts.get("confirmed", 0)
    cancelled_appointments = status_counts.get("cancelled", 0)
    completed_appointments = status_counts.get("completed", 0)

    # Total customers & conversations
    total_customers = db.execute(
        select(func.count(Customer.id)).where(Customer.business_id == business_id)
    ).scalar() or 0
    
    total_conversations = db.execute(
        select(func.count(Conversation.id)).where(Conversation.business_id == business_id)
    ).scalar() or 0

    # By service
    from app.models.scheduling import Service
    service_rows = db.execute(
        select(Service.name, func.count(Appointment.id))
        .join(Appointment, Appointment.service_id == Service.id)
        .where(Appointment.business_id == business_id)
        .group_by(Service.name)
    ).all()
    by_service = [{"name": r[0], "count": r[1]} for r in service_rows]

    # By staff
    from app.models.scheduling import StaffMember
    staff_rows = db.execute(
        select(StaffMember.name, func.count(Appointment.id))
        .join(Appointment, Appointment.staff_id == StaffMember.id)
        .where(Appointment.business_id == business_id)
        .group_by(StaffMember.name)
    ).all()
    by_staff = [{"name": r[0], "count": r[1]} for r in staff_rows]

    # By source
    source_rows = db.execute(
        select(Appointment.source, func.count(Appointment.id))
        .where(Appointment.business_id == business_id)
        .group_by(Appointment.source)
    ).all()
    by_source = [
        {"source": r[0].value if hasattr(r[0], "value") else str(r[0]), "count": r[1]}
        for r in source_rows
    ]

    # Conversations by channel
    channel_rows = db.execute(
        select(Conversation.channel, func.count(Conversation.id))
        .where(Conversation.business_id == business_id)
        .group_by(Conversation.channel)
    ).all()
    by_channel = [
        {"channel": r[0].value if hasattr(r[0], "value") else str(r[0]), "count": r[1]}
        for r in channel_rows
    ]

    return {
        "total_appointments": total_appointments,
        "confirmed_appointments": confirmed_appointments,
        "cancelled_appointments": cancelled_appointments,
        "completed_appointments": completed_appointments,
        "total_customers": total_customers,
        "total_conversations": total_conversations,
        "appointments_by_service": by_service,
        "appointments_by_staff": by_staff,
        "appointments_by_source": by_source,
        "conversations_by_channel": by_channel,
    }
