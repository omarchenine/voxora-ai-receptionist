"""Business onboarding, settings and role permission tests."""


def test_create_business_creates_owner_membership_and_settings(client, register_user, create_business):
    headers, user = register_user(email="owner-b@example.com")
    business = create_business(headers, name="Owner Biz", slug="owner-biz")
    assert business["role"] == "business_owner"
    assert business["status"] == "draft"
    assert business["public_booking_enabled"] is False

    # Tenant-scoped reads work with the header.
    current = client.get("/api/v1/businesses/current", headers={**headers, "X-Business-Id": business["id"]})
    assert current.status_code == 200
    assert current.json()["slug"] == "owner-biz"

    members = client.get(
        "/api/v1/businesses/current/members", headers={**headers, "X-Business-Id": business["id"]}
    )
    assert members.status_code == 200
    assert len(members.json()) == 1
    assert members.json()[0]["role"] == "business_owner"
    assert members.json()[0]["user_email"] == "owner-b@example.com"

    settings = client.get(
        "/api/v1/businesses/current/settings", headers={**headers, "X-Business-Id": business["id"]}
    )
    assert settings.status_code == 200
    assert settings.json()["receptionist_name"] == "Ava"


def test_duplicate_slug_conflicts(client, register_user, create_business):
    headers, _ = register_user(email="slug-a@example.com")
    create_business(headers, name="Slug One", slug="taken-slug")
    response = client.post(
        "/api/v1/businesses",
        json={"name": "Slug Two", "slug": "taken-slug", "timezone": "UTC"},
        headers=headers,
    )
    assert response.status_code == 409


def test_current_business_requires_header(client, register_user, create_business):
    headers, _ = register_user(email="nohdr@example.com")
    create_business(headers)
    response = client.get("/api/v1/businesses/current", headers=headers)
    assert response.status_code == 400


def test_invalid_business_header_rejected(client, register_user):
    headers, _ = register_user(email="badhdr@example.com")
    response = client.get(
        "/api/v1/businesses/current", headers={**headers, "X-Business-Id": "not-a-uuid"}
    )
    assert response.status_code == 400


def test_owner_can_update_business(client, register_user, create_business):
    headers, _ = register_user(email="upd-owner@example.com")
    business = create_business(headers)
    response = client.patch(
        "/api/v1/businesses/current",
        json={"name": "Renamed", "public_booking_enabled": True},
        headers={**headers, "X-Business-Id": business["id"]},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"
    assert response.json()["public_booking_enabled"] is True


def test_staff_cannot_update_business(client, register_user, create_business):
    owner_headers, _ = register_user(email="owner-staff@example.com")
    business = create_business(owner_headers)

    staff_headers, _ = register_user(email="staff-member@example.com")
    add = client.post(
        "/api/v1/businesses/current/members",
        json={"email": "staff-member@example.com", "role": "business_staff"},
        headers={**owner_headers, "X-Business-Id": business["id"]},
    )
    assert add.status_code == 201

    # Staff can read the tenant they belong to.
    read = client.get(
        "/api/v1/businesses/current", headers={**staff_headers, "X-Business-Id": business["id"]}
    )
    assert read.status_code == 200

    # But cannot mutate it.
    write = client.patch(
        "/api/v1/businesses/current",
        json={"name": "Hacked"},
        headers={**staff_headers, "X-Business-Id": business["id"]},
    )
    assert write.status_code == 403


def test_owner_can_update_settings(client, register_user, create_business):
    headers, _ = register_user(email="settings-owner@example.com")
    business = create_business(headers)
    response = client.patch(
        "/api/v1/businesses/current/settings",
        json={"receptionist_name": "Bella", "min_notice_minutes": 120},
        headers={**headers, "X-Business-Id": business["id"]},
    )
    assert response.status_code == 200
    assert response.json()["receptionist_name"] == "Bella"
    assert response.json()["min_notice_minutes"] == 120
