"""Public booking page tests (unauthenticated, slug resolved)."""

from __future__ import annotations

from datetime import date, timedelta


def _publish(client, owner_headers, business, name="Public Biz"):
    response = client.patch(
        "/api/v1/businesses/current",
        json={"public_booking_enabled": True},
        headers={**owner_headers, "X-Business-Id": business["id"]},
    )
    assert response.status_code == 200, response.text


def _next_open_day() -> date:
    target = date.today() + timedelta(days=2)
    while target.weekday() >= 5:
        target += timedelta(days=1)
    return target


def test_public_page_hidden_until_published(client, register_user, create_business):
    headers, _ = register_user(email="pub-hidden@example.com")
    business = create_business(headers, slug="hidden-biz")

    hidden = client.get("/api/v1/public/businesses/hidden-biz")
    assert hidden.status_code == 404

    _publish(client, headers, business)
    shown = client.get("/api/v1/public/businesses/hidden-biz")
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["slug"] == "hidden-biz"
    assert body["receptionist_name"] == "Ava"


def test_public_booking_end_to_end(client, register_user, create_business):
    headers, _ = register_user(email="pub-e2e@example.com")
    business = create_business(headers, slug="pub-e2e")
    scope = {**headers, "X-Business-Id": business["id"]}
    _publish(client, headers, business)

    service = client.post(
        "/api/v1/businesses/current/services",
        json={"name": "Public Cut", "duration_minutes": 30, "price": 25},
        headers=scope,
    ).json()

    services = client.get("/api/v1/public/businesses/pub-e2e/services")
    assert services.status_code == 200
    assert [s["name"] for s in services.json()] == ["Public Cut"]

    day = _next_open_day()
    slots = client.get(
        "/api/v1/public/businesses/pub-e2e/availability",
        params={"service_id": service["id"], "from_date": day.isoformat()},
    )
    assert slots.status_code == 200, slots.text
    assert slots.json()

    booking = client.post(
        "/api/v1/public/businesses/pub-e2e/appointments",
        json={
            "service_id": service["id"],
            "start_at": slots.json()[0]["start_at"],
            "customer_name": "Public Customer",
            "customer_email": "public@example.com",
        },
    )
    assert booking.status_code == 201, booking.text
    appointment = booking.json()
    assert appointment["status"] == "confirmed"
    assert appointment["customer_name"] == "Public Customer"

    lookup = client.get(f"/api/v1/public/appointments/{appointment['id']}")
    assert lookup.status_code == 200
    assert lookup.json()["service_name"] == "Public Cut"

    cancelled = client.post(f"/api/v1/public/appointments/{appointment['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


def test_public_booking_requires_active_service(client, register_user, create_business):
    headers, _ = register_user(email="pub-inactive@example.com")
    business = create_business(headers, slug="pub-inactive")
    scope = {**headers, "X-Business-Id": business["id"]}
    _publish(client, headers, business)

    service = client.post(
        "/api/v1/businesses/current/services",
        json={"name": "Hidden Service", "duration_minutes": 30, "active": False},
        headers=scope,
    ).json()

    services = client.get("/api/v1/public/businesses/pub-inactive/services")
    assert services.json() == []

    day = _next_open_day()
    response = client.post(
        "/api/v1/public/businesses/pub-inactive/appointments",
        json={
            "service_id": service["id"],
            "start_at": f"{day.isoformat()}T09:00:00+00:00",
            "customer_name": "Nobody",
        },
    )
    assert response.status_code == 400
