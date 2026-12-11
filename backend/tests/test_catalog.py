"""Services and staff management tests (Phase 2)."""

from __future__ import annotations

import uuid


def _tenant(headers: dict, business: dict) -> dict:
    return {**headers, "X-Business-Id": business["id"]}


def test_service_crud_lifecycle(client, register_user, create_business):
    headers, _ = register_user(email="svc-owner@example.com")
    business = create_business(headers, name="Svc Biz")
    scope = _tenant(headers, business)

    created = client.post(
        "/api/v1/businesses/current/services",
        json={
            "name": "Haircut",
            "duration_minutes": 30,
            "price": 45.0,
            "currency": "USD",
            "buffer_after_minutes": 10,
        },
        headers=scope,
    )
    assert created.status_code == 201, created.text
    service = created.json()
    assert service["name"] == "Haircut"
    assert service["duration_minutes"] == 30
    assert service["currency"] == "USD"

    listed = client.get("/api/v1/businesses/current/services", headers=scope)
    assert listed.status_code == 200
    assert [s["name"] for s in listed.json()] == ["Haircut"]

    updated = client.patch(
        f"/api/v1/businesses/current/services/{service['id']}",
        json={"price": 50.0, "active": False},
        headers=scope,
    )
    assert updated.status_code == 200
    assert updated.json()["price"] == 50.0
    assert updated.json()["active"] is False

    deleted = client.delete(
        f"/api/v1/businesses/current/services/{service['id']}", headers=scope
    )
    assert deleted.status_code == 204
    assert client.get("/api/v1/businesses/current/services", headers=scope).json() == []


def test_duplicate_service_name_conflicts(client, register_user, create_business):
    headers, _ = register_user(email="svc-dup@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)
    payload = {"name": "Massage", "duration_minutes": 60}
    assert (
        client.post("/api/v1/businesses/current/services", json=payload, headers=scope).status_code
        == 201
    )
    response = client.post(
        "/api/v1/businesses/current/services", json=payload, headers=scope
    )
    assert response.status_code == 409


def test_service_requires_owner(client, register_user, create_business):
    owner_headers, _ = register_user(email="svc-staff-owner@example.com")
    business = create_business(owner_headers)

    staff_headers, _ = register_user(email="svc-staff@example.com")
    client.post(
        "/api/v1/businesses/current/members",
        json={"email": "svc-staff@example.com", "role": "business_staff"},
        headers=_tenant(owner_headers, business),
    )

    response = client.post(
        "/api/v1/businesses/current/services",
        json={"name": "Blocked", "duration_minutes": 30},
        headers=_tenant(staff_headers, business),
    )
    assert response.status_code == 403

    # Staff can still read.
    listed = client.get(
        "/api/v1/businesses/current/services", headers=_tenant(staff_headers, business)
    )
    assert listed.status_code == 200


def test_staff_crud_with_service_assignment(client, register_user, create_business):
    headers, _ = register_user(email="staff-owner@example.com")
    business = create_business(headers)
    scope = _tenant(headers, business)

    svc = client.post(
        "/api/v1/businesses/current/services",
        json={"name": "Colour", "duration_minutes": 90},
        headers=scope,
    ).json()

    created = client.post(
        "/api/v1/businesses/current/staff",
        json={
            "name": "Jamie",
            "email": "jamie@example.com",
            "title": "Senior Stylist",
            "service_ids": [svc["id"]],
        },
        headers=scope,
    )
    assert created.status_code == 201, created.text
    member = created.json()
    assert member["name"] == "Jamie"
    assert member["service_ids"] == [svc["id"]]

    listed = client.get("/api/v1/businesses/current/staff", headers=scope)
    assert listed.status_code == 200
    assert listed.json()[0]["service_ids"] == [svc["id"]]

    updated = client.patch(
        f"/api/v1/businesses/current/staff/{member['id']}",
        json={"title": "Lead Stylist", "service_ids": []},
        headers=scope,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Lead Stylist"
    assert updated.json()["service_ids"] == []


def test_staff_unknown_service_rejected(client, register_user, create_business):
    headers, _ = register_user(email="staff-bad-svc@example.com")
    business = create_business(headers)
    response = client.post(
        "/api/v1/businesses/current/staff",
        json={"name": "Ghost", "service_ids": [str(uuid.uuid4())]},
        headers=_tenant(headers, business),
    )
    assert response.status_code == 400


def test_catalog_is_tenant_scoped(client, register_user, create_business):
    headers_a, _ = register_user(email="tenant-a@example.com")
    business_a = create_business(headers_a, name="Tenant A")
    headers_b, _ = register_user(email="tenant-b@example.com")
    business_b = create_business(headers_b, name="Tenant B")

    client.post(
        "/api/v1/businesses/current/services",
        json={"name": "Only A", "duration_minutes": 30},
        headers=_tenant(headers_a, business_a),
    )

    listed_b = client.get(
        "/api/v1/businesses/current/services", headers=_tenant(headers_b, business_b)
    )
    assert listed_b.status_code == 200
    assert listed_b.json() == []

    # Cross-tenant read of a specific service is a 404, never leakage.
    service_id = client.get(
        "/api/v1/businesses/current/services", headers=_tenant(headers_a, business_a)
    ).json()[0]["id"]
    cross = client.get(
        f"/api/v1/businesses/current/services/{service_id}",
        headers=_tenant(headers_b, business_b),
    )
    assert cross.status_code == 404

    # B cannot even target A's tenant id.
    forbidden = client.get(
        "/api/v1/businesses/current/services", headers=_tenant(headers_b, business_a)
    )
    assert forbidden.status_code == 403
