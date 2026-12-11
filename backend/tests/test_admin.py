"""Platform admin surface and tenant analytics tests.

Covers the Phase 7 endpoints: platform metrics, business listing/search and
status changes, user search, the audit log, and the tenant-scoped analytics and
audit endpoints. Everything is exercised through the real HTTP surface with a
real PostgreSQL-backed session (see ``conftest.py``), and counts are asserted
against the rows actually written.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.models.account import User
from app.models.conversation import Conversation
from app.models.customer import Appointment, Customer
from app.models.enums import (
    AppointmentSource,
    AppointmentStatus,
    BusinessStatus,
    ConversationChannel,
)
from app.models.scheduling import Service, StaffMember

# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _platform_admin(register_user, db):
    """Register a user and promote them to platform admin; return auth headers."""
    headers, payload = register_user(
        email="platform-admin@example.com", full_name="Platform Admin"
    )
    user = db.get(User, uuid.UUID(payload["id"]))
    user.is_platform_admin = True
    db.commit()
    return headers


def _seed_booking_data(db, business_id):
    """Create one service, one staff member, two customers, three appointments
    (confirmed / completed / cancelled) and one web-chat conversation."""
    service = Service(
        business_id=business_id,
        name="Haircut",
        duration_minutes=30,
        price=25,
        currency="USD",
    )
    staff = StaffMember(business_id=business_id, name="Adam")
    db.add_all([service, staff])
    db.flush()

    customer_one = Customer(business_id=business_id, name="Jane Cooper", phone="+15550100")
    customer_two = Customer(business_id=business_id, name="John Doe", phone="+15550101")
    db.add_all([customer_one, customer_two])
    db.flush()

    appointments = [
        Appointment(
            business_id=business_id,
            customer_id=customer_one.id,
            service_id=service.id,
            staff_id=staff.id,
            start_at=datetime(2025, 6, 15, 10, 0, tzinfo=timezone.utc),
            end_at=datetime(2025, 6, 15, 10, 30, tzinfo=timezone.utc),
            status=AppointmentStatus.CONFIRMED,
            source=AppointmentSource.AI_VOICE,
        ),
        Appointment(
            business_id=business_id,
            customer_id=customer_two.id,
            service_id=service.id,
            staff_id=staff.id,
            start_at=datetime(2025, 6, 14, 14, 0, tzinfo=timezone.utc),
            end_at=datetime(2025, 6, 14, 14, 30, tzinfo=timezone.utc),
            status=AppointmentStatus.COMPLETED,
            source=AppointmentSource.PUBLIC_BOOKING,
        ),
        Appointment(
            business_id=business_id,
            customer_id=customer_one.id,
            service_id=service.id,
            staff_id=None,
            start_at=datetime(2025, 6, 13, 11, 0, tzinfo=timezone.utc),
            end_at=datetime(2025, 6, 13, 11, 30, tzinfo=timezone.utc),
            status=AppointmentStatus.CANCELLED,
            source=AppointmentSource.PHONE,
        ),
    ]
    db.add_all(appointments)
    db.add(Conversation(business_id=business_id, channel=ConversationChannel.WEB_CHAT))
    db.commit()
    return service, staff


# --------------------------------------------------------------------------- #
# Platform metrics
# --------------------------------------------------------------------------- #


def test_metrics_requires_platform_admin(client, register_user):
    headers, _ = register_user(email="normal-user@example.com")

    assert client.get("/api/v1/admin/metrics", headers=headers).status_code == 403
    assert client.get("/api/v1/admin/metrics").status_code == 401


def test_metrics_counts_real_rows(client, register_user, create_business, db):
    admin_headers = _platform_admin(register_user, db)

    owner_a_headers, _ = register_user(email="owner-a@example.com")
    business_a = create_business(owner_a_headers, name="Business A", slug="metrics-a")
    owner_b_headers, _ = register_user(email="owner-b@example.com")
    business_b = create_business(owner_b_headers, name="Business B", slug="metrics-b")

    # Make one active and one suspended.
    from app.models.account import Business

    db.get(Business, uuid.UUID(business_a["id"])).status = BusinessStatus.ACTIVE
    db.get(Business, uuid.UUID(business_b["id"])).status = BusinessStatus.SUSPENDED
    db.commit()

    _seed_booking_data(db, uuid.UUID(business_a["id"]))

    response = client.get("/api/v1/admin/metrics", headers=admin_headers)
    assert response.status_code == 200
    body = response.json()

    assert body["total_businesses"] == 2
    assert body["active_businesses"] == 1
    assert body["suspended_businesses"] == 1
    assert body["total_appointments"] == 3
    assert body["total_conversations"] == 1
    assert body["total_users"] == db.query(User).count()


# --------------------------------------------------------------------------- #
# Business listing / search / status
# --------------------------------------------------------------------------- #


def test_list_businesses_and_search(client, register_user, create_business, db):
    admin_headers = _platform_admin(register_user, db)

    owner_headers, _ = register_user(email="owner-list@example.com")
    create_business(owner_headers, name="Elite Barber Studio", slug="elite-barber")
    create_business(owner_headers, name="Smile Dental Clinic", slug="smile-dental")

    everything = client.get("/api/v1/admin/businesses", headers=admin_headers)
    assert everything.status_code == 200
    names = {b["name"] for b in everything.json()}
    assert names == {"Elite Barber Studio", "Smile Dental Clinic"}

    sample = everything.json()[0]
    for key in (
        "id",
        "name",
        "slug",
        "status",
        "appointment_count",
        "conversation_count",
        "owner_email",
    ):
        assert key in sample

    filtered = client.get(
        "/api/v1/admin/businesses", params={"search": "elite"}, headers=admin_headers
    )
    assert filtered.status_code == 200
    results = filtered.json()
    assert len(results) == 1
    assert results[0]["name"] == "Elite Barber Studio"


def test_update_business_status(client, register_user, create_business, db):
    admin_headers = _platform_admin(register_user, db)

    owner_headers, _ = register_user(email="owner-status@example.com")
    business = create_business(owner_headers, name="Status Co", slug="status-co")

    response = client.patch(
        f"/api/v1/admin/businesses/{business['id']}/status",
        params={"status": "suspended"},
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "suspended"

    from app.models.account import Business

    assert db.get(Business, uuid.UUID(business["id"])).status == BusinessStatus.SUSPENDED

    # The change is written to the audit log.
    logs = client.get(
        "/api/v1/admin/audit-logs",
        params={"business_id": business["id"]},
        headers=admin_headers,
    ).json()
    assert any(log["action"] == "admin.business_status_updated" for log in logs)


def test_update_business_status_errors(client, register_user, create_business, db):
    admin_headers = _platform_admin(register_user, db)
    owner_headers, _ = register_user(email="owner-err@example.com")
    business = create_business(owner_headers, name="Err Co", slug="err-co")

    missing = client.patch(
        f"/api/v1/admin/businesses/{uuid.uuid4()}/status",
        params={"status": "active"},
        headers=admin_headers,
    )
    assert missing.status_code == 404

    invalid = client.patch(
        f"/api/v1/admin/businesses/{business['id']}/status",
        params={"status": "not-a-status"},
        headers=admin_headers,
    )
    assert invalid.status_code == 422

    # A non-admin cannot change status.
    forbidden = client.patch(
        f"/api/v1/admin/businesses/{business['id']}/status",
        params={"status": "active"},
        headers=owner_headers,
    )
    assert forbidden.status_code == 403


# --------------------------------------------------------------------------- #
# Users & audit logs
# --------------------------------------------------------------------------- #


def test_list_users_with_search(client, register_user, db):
    admin_headers = _platform_admin(register_user, db)
    register_user(email="find-me@example.com", full_name="Findable Person")

    all_users = client.get("/api/v1/admin/users", headers=admin_headers)
    assert all_users.status_code == 200
    sample = all_users.json()[0]
    for key in ("id", "email", "full_name", "is_active", "is_platform_admin", "business_count"):
        assert key in sample

    filtered = client.get(
        "/api/v1/admin/users", params={"search": "find-me"}, headers=admin_headers
    ).json()
    assert [u["email"] for u in filtered] == ["find-me@example.com"]


def test_audit_logs_filter_and_limit(client, register_user, create_business, db):
    admin_headers = _platform_admin(register_user, db)

    owner_a_headers, _ = register_user(email="audit-a@example.com")
    business_a = create_business(owner_a_headers, name="Audit A", slug="audit-a")
    owner_b_headers, _ = register_user(email="audit-b@example.com")
    create_business(owner_b_headers, name="Audit B", slug="audit-b")

    scoped = client.get(
        "/api/v1/admin/audit-logs",
        params={"business_id": business_a["id"]},
        headers=admin_headers,
    )
    assert scoped.status_code == 200
    logs = scoped.json()
    assert logs, "expected audit entries for the business"
    assert all(log["business_id"] == business_a["id"] for log in logs)

    limited = client.get(
        "/api/v1/admin/audit-logs", params={"limit": 1}, headers=admin_headers
    )
    assert limited.status_code == 200
    assert len(limited.json()) == 1


def test_audit_logs_requires_admin(client, register_user):
    headers, _ = register_user(email="peek@example.com")
    assert client.get("/api/v1/admin/audit-logs", headers=headers).status_code == 403


# --------------------------------------------------------------------------- #
# Tenant analytics
# --------------------------------------------------------------------------- #


def test_tenant_analytics_aggregates(client, register_user, create_business, db):
    headers, _ = register_user(email="analytics-owner@example.com")
    business = create_business(headers, name="Analytics Co", slug="analytics-co")
    business_id = uuid.UUID(business["id"])
    _seed_booking_data(db, business_id)

    response = client.get(
        "/api/v1/businesses/current/analytics",
        headers={**headers, "X-Business-Id": business["id"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["total_appointments"] == 3
    assert body["confirmed_appointments"] == 1
    assert body["completed_appointments"] == 1
    assert body["cancelled_appointments"] == 1
    assert body["total_customers"] == 2
    assert body["total_conversations"] == 1

    assert body["appointments_by_service"] == [{"name": "Haircut", "count": 3}]
    assert body["appointments_by_staff"] == [{"name": "Adam", "count": 2}]
    assert {row["source"] for row in body["appointments_by_source"]} == {
        "ai_voice",
        "public_booking",
        "phone",
    }
    assert body["conversations_by_channel"] == [{"channel": "web_chat", "count": 1}]


def test_tenant_analytics_is_isolated(client, register_user, create_business, db):
    owner_headers, _ = register_user(email="analytics-a@example.com")
    business_a = create_business(owner_headers, name="A Co", slug="analytics-a")
    _seed_booking_data(db, uuid.UUID(business_a["id"]))

    outsider_headers, _ = register_user(email="analytics-outsider@example.com")

    # A non-member supplying the business id directly is rejected.
    response = client.get(
        "/api/v1/businesses/current/analytics",
        headers={**outsider_headers, "X-Business-Id": business_a["id"]},
    )
    assert response.status_code == 403


def test_tenant_audit_logs_scoped_and_require_owner_membership(
    client, register_user, create_business, db
):
    owner_headers, _ = register_user(email="tlogs-a@example.com")
    business_a = create_business(owner_headers, name="Logs A", slug="tlogs-a")
    owner_b_headers, _ = register_user(email="tlogs-b@example.com")
    create_business(owner_b_headers, name="Logs B", slug="tlogs-b")

    scoped = client.get(
        "/api/v1/businesses/current/audit-logs",
        headers={**owner_headers, "X-Business-Id": business_a["id"]},
    )
    assert scoped.status_code == 200
    logs = scoped.json()
    assert logs and all(log["business_id"] == business_a["id"] for log in logs)

    # A non-member cannot read another business's audit log.
    response = client.get(
        "/api/v1/businesses/current/audit-logs",
        headers={**owner_b_headers, "X-Business-Id": business_a["id"]},
    )
    assert response.status_code == 403
