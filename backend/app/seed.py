"""Seed the database with demo data.

Idempotent: running it repeatedly will not create duplicates. It is safe to run
on a fresh database (``python -m app.seed``).

Demo credentials are documented in the README and are for local use only.
"""

from __future__ import annotations

from datetime import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.account import (
    Business,
    BusinessMember,
    BusinessSettings,
    Organization,
    User,
)
from app.models.enums import (
    BusinessStatus,
    KnowledgeCategory,
    UserRole,
)
from app.models.knowledge import KnowledgeDocument
from app.models.scheduling import (
    BusinessHours,
    Service,
    StaffAvailability,
    StaffMember,
    StaffService,
)
from app.services.business_service import default_business_hours

# --- Demo credentials (local only) -----------------------------------------
PLATFORM_ADMIN = ("admin@voxora.dev", "Admin12345!", "Platform Admin")
OWNER_PASSWORD = "Demo12345!"
STAFF_PASSWORD = "Staff12345!"


def _get_or_create_user(
    db: Session,
    email: str,
    password: str,
    full_name: str,
    *,
    is_platform_admin: bool = False,
) -> User:
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is not None:
        return user
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        is_active=True,
        is_platform_admin=is_platform_admin,
    )
    db.add(user)
    db.flush()
    return user


def _get_or_create_org(db: Session, name: str, slug: str, owner: User) -> Organization:
    org = db.execute(select(Organization).where(Organization.slug == slug)).scalar_one_or_none()
    if org is not None:
        return org
    org = Organization(name=name, slug=slug, owner_user_id=owner.id)
    db.add(org)
    db.flush()
    return org


def _get_or_create_business(
    db: Session,
    *,
    org: Organization,
    name: str,
    slug: str,
    description: str,
    category: str,
    address: str,
    timezone: str,
    phone: str,
    email: str,
) -> Business:
    business = db.execute(select(Business).where(Business.slug == slug)).scalar_one_or_none()
    if business is not None:
        return business
    business = Business(
        organization_id=org.id,
        name=name,
        slug=slug,
        description=description,
        category=category,
        address=address,
        timezone=timezone,
        phone=phone,
        email=email,
        status=BusinessStatus.ACTIVE,
        public_booking_enabled=True,
    )
    db.add(business)
    db.flush()
    db.add(BusinessSettings(business_id=business.id))
    for hours in default_business_hours(business.id):
        db.add(hours)
    db.flush()
    return business


def _add_member(db: Session, business: Business, user: User, role: UserRole) -> None:
    exists = db.execute(
        select(BusinessMember).where(
            BusinessMember.business_id == business.id,
            BusinessMember.user_id == user.id,
        )
    ).scalar_one_or_none()
    if exists is None:
        db.add(BusinessMember(business_id=business.id, user_id=user.id, role=role))


def _get_or_create_service(
    db: Session,
    business: Business,
    name: str,
    duration: int,
    price: float,
    description: str,
) -> Service:
    service = db.execute(
        select(Service).where(Service.business_id == business.id, Service.name == name)
    ).scalar_one_or_none()
    if service is not None:
        return service
    service = Service(
        business_id=business.id,
        name=name,
        description=description,
        duration_minutes=duration,
        price=price,
        currency="USD",
    )
    db.add(service)
    db.flush()
    return service


def _get_or_create_staff(
    db: Session,
    business: Business,
    name: str,
    *,
    email: str | None = None,
    title: str | None = None,
    user: User | None = None,
) -> StaffMember:
    staff = db.execute(
        select(StaffMember).where(
            StaffMember.business_id == business.id, StaffMember.name == name
        )
    ).scalar_one_or_none()
    if staff is not None:
        return staff
    staff = StaffMember(
        business_id=business.id,
        user_id=user.id if user else None,
        name=name,
        email=email,
        title=title,
        active=True,
    )
    db.add(staff)
    db.flush()
    return staff


def _assign_services(db: Session, staff: StaffMember, services: list[Service]) -> None:
    for service in services:
        exists = db.execute(
            select(StaffService).where(
                StaffService.staff_id == staff.id,
                StaffService.service_id == service.id,
            )
        ).scalar_one_or_none()
        if exists is None:
            db.add(StaffService(staff_id=staff.id, service_id=service.id))


def _set_availability(
    db: Session, staff: StaffMember, weekdays: list[int], start: time, end: time
) -> None:
    if db.execute(
        select(StaffAvailability).where(StaffAvailability.staff_id == staff.id)
    ).first() is not None:
        return
    for weekday in weekdays:
        db.add(
            StaffAvailability(
                staff_id=staff.id,
                weekday=weekday,
                start_time=start,
                end_time=end,
                is_available=True,
            )
        )


def _set_hours(
    db: Session, business: Business, weekdays: list[int], open_time: time, close_time: time
) -> None:
    rows = db.execute(
        select(BusinessHours).where(BusinessHours.business_id == business.id)
    ).scalars().all()
    for row in rows:
        if row.weekday in weekdays:
            row.is_closed = False
            row.open_time = open_time
            row.close_time = close_time


def _add_knowledge(
    db: Session,
    business: Business,
    title: str,
    content: str,
    category: KnowledgeCategory,
) -> None:
    exists = db.execute(
        select(KnowledgeDocument).where(
            KnowledgeDocument.business_id == business.id,
            KnowledgeDocument.title == title,
        )
    ).scalar_one_or_none()
    if exists is None:
        db.add(
            KnowledgeDocument(
                business_id=business.id,
                title=title,
                content=content,
                category=category,
            )
        )


# ---------------------------------------------------------------------------


def seed_elite_barber(db: Session) -> None:
    owner = _get_or_create_user(
        db, "owner@elitebarber.dev", OWNER_PASSWORD, "Olivia Barber"
    )
    org = _get_or_create_org(db, "Elite Group", "elite-group", owner)
    business = _get_or_create_business(
        db,
        org=org,
        name="Elite Barber Studio",
        slug="elite-barber-studio",
        description="Premium men's grooming: precision haircuts, beard sculpting and hot towel shaves.",
        category="barbershop",
        address="12 King Street, Springfield",
        timezone="America/New_York",
        phone="+1-555-0101",
        email="hello@elitebarber.dev",
    )
    _add_member(db, business, owner, UserRole.BUSINESS_OWNER)
    _set_hours(db, business, [5], time(9, 0), time(14, 0))  # open Saturday

    adam_user = _get_or_create_user(db, "adam@elitebarber.dev", STAFF_PASSWORD, "Adam Reyes")
    ryan_user = _get_or_create_user(db, "ryan@elitebarber.dev", STAFF_PASSWORD, "Ryan Cole")
    _add_member(db, business, adam_user, UserRole.BUSINESS_STAFF)
    _add_member(db, business, ryan_user, UserRole.BUSINESS_STAFF)

    haircut = _get_or_create_service(db, business, "Haircut", 30, 30, "Classic scissor haircut and styling.")
    beard = _get_or_create_service(db, business, "Beard Trim", 20, 15, "Beard shaping and tidy with hot towel.")
    both = _get_or_create_service(db, business, "Haircut & Beard", 45, 40, "Haircut plus beard sculpting package.")

    for name, user, title in [("Adam", adam_user, "Master Barber"), ("Ryan", ryan_user, "Barber")]:
        staff = _get_or_create_staff(
            db, business, name, email=user.email, title=title, user=user
        )
        _assign_services(db, staff, [haircut, beard, both])
        _set_availability(db, staff, [0, 1, 2, 3, 4, 5], time(9, 0), time(17, 0))

    _add_knowledge(
        db,
        business,
        "Cancellation policy",
        "Please cancel or reschedule at least 24 hours before your appointment. "
        "Late cancellations may be subject to a 50% fee.",
        KnowledgeCategory.CANCELLATION,
    )
    _add_knowledge(
        db,
        business,
        "Walk-ins",
        "Walk-ins are welcome when a barber is free, but booking ahead is recommended on weekends.",
        KnowledgeCategory.FAQ,
    )


def seed_smile_dental(db: Session) -> None:
    owner = _get_or_create_user(
        db, "owner@smiledental.dev", OWNER_PASSWORD, "Dr. Nadia Smith"
    )
    org = _get_or_create_org(db, "Smile Dental Group", "smile-dental-group", owner)
    business = _get_or_create_business(
        db,
        org=org,
        name="Smile Dental Clinic",
        slug="smile-dental-clinic",
        description="Family dental clinic offering checkups, hygiene and consultations.",
        category="dental_clinic",
        address="48 River Road, Springfield",
        timezone="America/New_York",
        phone="+1-555-0202",
        email="reception@smiledental.dev",
    )
    _add_member(db, business, owner, UserRole.BUSINESS_OWNER)

    sara_user = _get_or_create_user(db, "sara@smiledental.dev", STAFF_PASSWORD, "Dr. Sara Ali")
    karim_user = _get_or_create_user(db, "karim@smiledental.dev", STAFF_PASSWORD, "Dr. Karim Haddad")
    _add_member(db, business, sara_user, UserRole.BUSINESS_STAFF)
    _add_member(db, business, karim_user, UserRole.BUSINESS_STAFF)

    checkup = _get_or_create_service(db, business, "Routine Checkup", 30, 80, "General dental examination.")
    cleaning = _get_or_create_service(db, business, "Cleaning", 45, 120, "Professional dental cleaning and polish.")
    consult = _get_or_create_service(db, business, "Consultation", 20, 60, "Discuss treatment options with a dentist.")

    for name, user, title in [
        ("Dr. Sara", sara_user, "Dentist"),
        ("Dr. Karim", karim_user, "Dentist"),
    ]:
        staff = _get_or_create_staff(
            db, business, name, email=user.email, title=title, user=user
        )
        _assign_services(db, staff, [checkup, cleaning, consult])
        _set_availability(db, staff, [0, 1, 2, 3, 4], time(8, 30), time(17, 0))

    _add_knowledge(
        db,
        business,
        "Clinical scope",
        "Our receptionist can help with administrative scheduling and general clinic information only. "
        "It cannot provide diagnoses, prescriptions or clinical advice. "
        "Please consult a dentist for any clinical or medical concern.",
        KnowledgeCategory.POLICY,
    )
    _add_knowledge(
        db,
        business,
        "Appointment preparation",
        "Please arrive 10 minutes early. Bring your insurance card and a list of current medications.",
        KnowledgeCategory.PREPARATION,
    )


def seed_autocare(db: Session) -> None:
    owner = _get_or_create_user(
        db, "owner@autocare.dev", OWNER_PASSWORD, "Marco Ferrari"
    )
    org = _get_or_create_org(db, "AutoCare Group", "autocare-group", owner)
    business = _get_or_create_business(
        db,
        org=org,
        name="AutoCare Garage",
        slug="autocare-garage",
        description="Independent auto repair garage for servicing, inspections and tyres.",
        category="auto_repair",
        address="9 Industrial Way, Springfield",
        timezone="America/New_York",
        phone="+1-555-0303",
        email="service@autocare.dev",
    )
    _add_member(db, business, owner, UserRole.BUSINESS_OWNER)

    oil = _get_or_create_service(db, business, "Oil Change", 45, 60, "Engine oil and filter replacement.")
    inspection = _get_or_create_service(db, business, "Vehicle Inspection", 60, 100, "Full multi-point vehicle inspection.")
    tyres = _get_or_create_service(db, business, "Tire Replacement", 90, 200, "Replace and fit up to four tyres.")

    for name, title in [("Mike", "Senior Mechanic"), ("Leo", "Mechanic")]:
        staff = _get_or_create_staff(db, business, name, title=title)
        _assign_services(db, staff, [oil, inspection, tyres])
        _set_availability(db, staff, [0, 1, 2, 3, 4, 5], time(8, 0), time(18, 0))

    _add_knowledge(
        db,
        business,
        "Waiting on site",
        "We have a waiting area with free Wi-Fi and coffee. Most services are completed same-day.",
        KnowledgeCategory.FAQ,
    )


def seed(db: Session) -> None:
    _get_or_create_user(db, *PLATFORM_ADMIN, is_platform_admin=True)
    seed_elite_barber(db)
    seed_smile_dental(db)
    seed_autocare(db)
    db.commit()


def main() -> None:
    db = SessionLocal()
    try:
        seed(db)
        print("Seed complete.")
        print(f"  Platform admin : {PLATFORM_ADMIN[0]} / {PLATFORM_ADMIN[1]}")
        print(f"  Owners         : owner@elitebarber.dev | owner@smiledental.dev | owner@autocare.dev")
        print(f"  Owner password : {OWNER_PASSWORD}")
        print(f"  Staff password : {STAFF_PASSWORD}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
