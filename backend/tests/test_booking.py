"""Booking engine tests: availability, conflict prevention, reschedule, cancel."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone


def _tenant(headers: dict, business: dict) -> dict:
    return {**headers, "X-Business-Id": business["id"]}


def _next_open_day(days_ahead: int = 2) -> date:
    """A weekday (Mon-Fri) at least ``days_ahead`` from today, within 60 days."""
    target = date.today() + timedelta(days=days_ahead)
    while target.weekday() >= 5:
        target += timedelta(days=1)
    return target


def _service(client, scope, **overrides) -> dict:
    payload = {"name": "Consultation", "duration_minutes": 30, **overrides}
    response = client.post(
        "/api/v1/businesses/current/services", json=payload, headers=scope
    )
    assert response.status_code == 201, response.text
    return response.json()


def _availability(client, scope, service_id, day: date, **params) -> list[dict]:
    response = client.get(
        "/api/v1/businesses/current/appointments/availability",
        params={"service_id": service_id, "from_date": day.isoformat(), **params},
        headers=scope,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_availability_within_business_hours(client, register_user, create_business):
    headers, _ = register_user(email="avail-biz@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)
    service = _service(client, scope)

    day = _next_open_day()
    slots = _availability(client, scope, service["id"], day)
    assert slots, "expected bookable slots on an open weekday"

    first = datetime.fromisoformat(slots[0]["start_at"])
    last = datetime.fromisoformat(slots[-1]["end_at"])
    assert first.hour == 9 and first.minute == 0
    # Business hours are 09:00-17:00 (UTC in tests).
    assert last.hour <= 17
    for slot in slots:
        start = datetime.fromisoformat(slot["start_at"])
        end = datetime.fromisoformat(slot["end_at"])
        assert start.weekday() < 5
        assert (end - start) == timedelta(minutes=30)


def test_availability_closed_on_weekend(client, register_user, create_business):
    headers, _ = register_user(email="avail-weekend@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)
    service = _service(client, scope)

    saturday = date.today() + timedelta(days=1)
    while saturday.weekday() != 5:
        saturday += timedelta(days=1)
    assert _availability(client, scope, service["id"], saturday) == []


def test_availability_hidden_on_holiday(client, register_user, create_business):
    headers, _ = register_user(email="avail-holiday@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)
    service = _service(client, scope)

    day = _next_open_day()
    assert _availability(client, scope, service["id"], day)
    created = client.post(
        "/api/v1/businesses/current/schedule/holidays",
        json={"holiday_date": day.isoformat(), "name": "Closed"},
        headers=scope,
    )
    assert created.status_code == 201
    assert _availability(client, scope, service["id"], day) == []


def test_create_appointment_and_conflict_prevention(client, register_user, create_business):
    headers, _ = register_user(email="book-owner@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)
    service = _service(client, scope)

    day = _next_open_day()
    slots = _availability(client, scope, service["id"], day)
    start_at = slots[0]["start_at"]

    first = client.post(
        "/api/v1/businesses/current/appointments",
        json={
            "service_id": service["id"],
            "start_at": start_at,
            "customer_name": "Jane Doe",
            "customer_phone": "+1 555 0100",
        },
        headers=scope,
    )
    assert first.status_code == 201, first.text
    appointment = first.json()
    assert appointment["status"] == "confirmed"
    assert appointment["customer_name"] == "Jane Doe"
    assert appointment["service_name"] == "Consultation"

    # The same slot is no longer offered.
    remaining = _availability(client, scope, service["id"], day)
    assert start_at not in [s["start_at"] for s in remaining]

    # Booking it again is rejected.
    second = client.post(
        "/api/v1/businesses/current/appointments",
        json={
            "service_id": service["id"],
            "start_at": start_at,
            "customer_name": "John Smith",
        },
        headers=scope,
    )
    assert second.status_code == 409


def test_booking_outside_hours_rejected(client, register_user, create_business):
    headers, _ = register_user(email="book-outside@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)
    service = _service(client, scope)

    day = _next_open_day()
    # 03:00 UTC is outside 09:00-17:00 business hours.
    bad_start = datetime(day.year, day.month, day.day, 3, 0, tzinfo=timezone.utc)
    response = client.post(
        "/api/v1/businesses/current/appointments",
        json={
            "service_id": service["id"],
            "start_at": bad_start.isoformat(),
            "customer_name": "Night Owl",
        },
        headers=scope,
    )
    assert response.status_code == 409


def test_reschedule_and_cancel(client, register_user, create_business):
    headers, _ = register_user(email="book-resched@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)
    service = _service(client, scope)

    day = _next_open_day()
    slots = _availability(client, scope, service["id"], day)
    first_slot = slots[0]["start_at"]
    # Pick a later slot that does not overlap the first (30-min service).
    first_dt = datetime.fromisoformat(first_slot)
    second_slot = next(
        s["start_at"]
        for s in slots
        if datetime.fromisoformat(s["start_at"]) >= first_dt + timedelta(minutes=30)
    )

    created = client.post(
        "/api/v1/businesses/current/appointments",
        json={
            "service_id": service["id"],
            "start_at": first_slot,
            "customer_name": "Reschedule Me",
        },
        headers=scope,
    )
    assert created.status_code == 201
    appointment_id = created.json()["id"]

    rescheduled = client.post(
        f"/api/v1/businesses/current/appointments/{appointment_id}/reschedule",
        json={"start_at": second_slot},
        headers=scope,
    )
    assert rescheduled.status_code == 200, rescheduled.text
    assert rescheduled.json()["start_at"] == second_slot

    # Freed slot is offered again.
    remaining = _availability(client, scope, service["id"], day)
    starts = [s["start_at"] for s in remaining]
    assert first_slot in starts
    assert second_slot not in starts

    cancelled = client.post(
        f"/api/v1/businesses/current/appointments/{appointment_id}/cancel",
        headers=scope,
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    after_cancel = _availability(client, scope, service["id"], day)
    assert second_slot in [s["start_at"] for s in after_cancel]


def test_staff_conflict_is_per_staff(client, register_user, create_business):
    headers, _ = register_user(email="book-staff@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)
    service = _service(client, scope, name="Haircut")

    staff = client.post(
        "/api/v1/businesses/current/staff",
        json={"name": "Alex", "service_ids": [service["id"]]},
        headers=scope,
    ).json()

    day = _next_open_day()
    slots = _availability(client, scope, service["id"], day, staff_id=staff["id"])
    assert slots
    assert all(s["staff_id"] == staff["id"] for s in slots)
    start_at = slots[0]["start_at"]

    created = client.post(
        "/api/v1/businesses/current/appointments",
        json={
            "service_id": service["id"],
            "staff_id": staff["id"],
            "start_at": start_at,
            "customer_name": "Client One",
        },
        headers=scope,
    )
    assert created.status_code == 201, created.text
    assert created.json()["staff_name"] == "Alex"

    duplicate = client.post(
        "/api/v1/businesses/current/appointments",
        json={
            "service_id": service["id"],
            "staff_id": staff["id"],
            "start_at": start_at,
            "customer_name": "Client Two",
        },
        headers=scope,
    )
    assert duplicate.status_code == 409


def test_appointments_are_tenant_scoped(client, register_user, create_business):
    headers_a, _ = register_user(email="book-tenant-a@example.com")
    business_a = create_business(headers_a, name="Tenant A")
    headers_b, _ = register_user(email="book-tenant-b@example.com")
    business_b = create_business(headers_b, name="Tenant B")

    service = _service(client, _tenant(headers_a, business_a))
    day = _next_open_day()
    slots = _availability(client, _tenant(headers_a, business_a), service["id"], day)
    created = client.post(
        "/api/v1/businesses/current/appointments",
        json={
            "service_id": service["id"],
            "start_at": slots[0]["start_at"],
            "customer_name": "Private",
        },
        headers=_tenant(headers_a, business_a),
    ).json()

    # Tenant B sees none of tenant A's appointments.
    listed_b = client.get(
        "/api/v1/businesses/current/appointments", headers=_tenant(headers_b, business_b)
    )
    assert listed_b.status_code == 200
    assert listed_b.json() == []

    # Tenant B cannot read a specific appointment from tenant A.
    cross = client.get(
        f"/api/v1/businesses/current/appointments/{created['id']}",
        headers=_tenant(headers_b, business_b),
    )
    assert cross.status_code == 404
