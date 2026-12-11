"""Business hours, staff availability, holidays and exceptions tests (Phase 2)."""

from __future__ import annotations


def _tenant(headers: dict, business: dict) -> dict:
    return {**headers, "X-Business-Id": business["id"]}


def _staff_scope(client, headers, business, name="Alex"):
    return client.post(
        "/api/v1/businesses/current/staff",
        json={"name": name},
        headers=_tenant(headers, business),
    ).json()


def test_business_hours_upsert_replaces_set(client, register_user, create_business):
    headers, _ = register_user(email="hours-owner@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)

    payload = {
        "slots": [
            {"weekday": 0, "is_closed": False, "open_time": "09:00:00", "close_time": "17:00:00"},
            {"weekday": 1, "is_closed": False, "open_time": "10:00:00", "close_time": "18:00:00"},
            {"weekday": 6, "is_closed": True, "open_time": "09:00:00", "close_time": "17:00:00"},
        ]
    }
    created = client.put("/api/v1/businesses/current/schedule/hours", json=payload, headers=scope)
    assert created.status_code == 200, created.text
    assert len(created.json()) == 3

    # Replace with a single slot.
    replaced = client.put(
        "/api/v1/businesses/current/schedule/hours",
        json={"slots": [{"weekday": 2, "open_time": "08:00:00", "close_time": "12:00:00"}]},
        headers=scope,
    )
    assert replaced.status_code == 200
    body = replaced.json()
    assert len(body) == 1
    assert body[0]["weekday"] == 2

    fetched = client.get("/api/v1/businesses/current/schedule/hours", headers=scope)
    assert fetched.status_code == 200
    assert len(fetched.json()) == 1


def test_business_hours_validation(client, register_user, create_business):
    headers, _ = register_user(email="hours-invalid@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)

    duplicate = client.put(
        "/api/v1/businesses/current/schedule/hours",
        json={
            "slots": [
                {"weekday": 0, "open_time": "09:00:00", "close_time": "17:00:00"},
                {"weekday": 0, "open_time": "09:00:00", "close_time": "17:00:00"},
            ]
        },
        headers=scope,
    )
    assert duplicate.status_code == 400

    inverted = client.put(
        "/api/v1/businesses/current/schedule/hours",
        json={"slots": [{"weekday": 0, "open_time": "17:00:00", "close_time": "09:00:00"}]},
        headers=scope,
    )
    assert inverted.status_code == 400


def test_staff_availability_roundtrip(client, register_user, create_business):
    headers, _ = register_user(email="avail-owner@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)
    staff = _staff_scope(client, headers, business)

    payload = {
        "slots": [
            {"weekday": 0, "start_time": "09:00:00", "end_time": "12:00:00", "is_available": True},
            {"weekday": 0, "start_time": "13:00:00", "end_time": "17:00:00", "is_available": True},
        ]
    }
    created = client.put(
        f"/api/v1/businesses/current/schedule/staff/{staff['id']}/availability",
        json=payload,
        headers=scope,
    )
    assert created.status_code == 200, created.text
    assert len(created.json()) == 2

    fetched = client.get(
        f"/api/v1/businesses/current/schedule/staff/{staff['id']}/availability",
        headers=scope,
    )
    assert len(fetched.json()) == 2


def test_holiday_duplicate_conflicts(client, register_user, create_business):
    headers, _ = register_user(email="holiday-owner@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)

    payload = {"holiday_date": "2026-12-25", "name": "Christmas Day"}
    created = client.post("/api/v1/businesses/current/schedule/holidays", json=payload, headers=scope)
    assert created.status_code == 201, created.text
    holiday_id = created.json()["id"]

    duplicate = client.post(
        "/api/v1/businesses/current/schedule/holidays", json=payload, headers=scope
    )
    assert duplicate.status_code == 409

    deleted = client.delete(
        f"/api/v1/businesses/current/schedule/holidays/{holiday_id}", headers=scope
    )
    assert deleted.status_code == 204
    assert client.get("/api/v1/businesses/current/schedule/holidays", headers=scope).json() == []


def test_schedule_exception_validation_and_crud(client, register_user, create_business):
    headers, _ = register_user(email="exc-owner@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)

    # Open exception requires a valid window.
    invalid = client.post(
        "/api/v1/businesses/current/schedule/exceptions",
        json={"exception_date": "2026-07-04", "is_closed": False, "start_time": "09:00:00"},
        headers=scope,
    )
    assert invalid.status_code == 422

    created = client.post(
        "/api/v1/businesses/current/schedule/exceptions",
        json={"exception_date": "2026-07-04", "is_closed": True, "reason": "Independence Day"},
        headers=scope,
    )
    assert created.status_code == 201, created.text
    assert created.json()["is_closed"] is True

    deleted = client.delete(
        f"/api/v1/businesses/current/schedule/exceptions/{created.json()['id']}",
        headers=scope,
    )
    assert deleted.status_code == 204


def test_schedule_requires_owner_for_writes(client, register_user, create_business):
    owner_headers, _ = register_user(email="sched-owner@example.com")
    business = create_business(owner_headers)

    staff_headers, _ = register_user(email="sched-staff@example.com")
    client.post(
        "/api/v1/businesses/current/members",
        json={"email": "sched-staff@example.com", "role": "business_staff"},
        headers=_tenant(owner_headers, business),
    )

    write = client.put(
        "/api/v1/businesses/current/schedule/hours",
        json={"slots": [{"weekday": 0, "open_time": "09:00:00", "close_time": "17:00:00"}]},
        headers=_tenant(staff_headers, business),
    )
    assert write.status_code == 403

    read = client.get(
        "/api/v1/businesses/current/schedule/hours", headers=_tenant(staff_headers, business)
    )
    assert read.status_code == 200
