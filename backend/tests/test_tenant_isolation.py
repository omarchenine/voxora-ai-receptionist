"""Tenant isolation tests — the core security requirement.

Business A must never be able to read, update, cancel or list Business B's
records, even when the client supplies Business B's id directly.
"""


def _setup_two_tenants(client, register_user, create_business):
    headers_a, _ = register_user(email="owner-a@example.com")
    business_a = create_business(headers_a, name="Business A", slug="business-a")

    headers_b, _ = register_user(email="owner-b2@example.com")
    business_b = create_business(headers_b, name="Business B", slug="business-b")

    return (headers_a, business_a), (headers_b, business_b)


def test_cannot_read_other_tenants_business(client, register_user, create_business):
    (headers_a, business_a), (headers_b, business_b) = _setup_two_tenants(
        client, register_user, create_business
    )

    # Owner A supplies Business B's id directly.
    response = client.get(
        "/api/v1/businesses/current", headers={**headers_a, "X-Business-Id": business_b["id"]}
    )
    assert response.status_code == 403


def test_cannot_update_other_tenants_business(client, register_user, create_business):
    (headers_a, _), (_, business_b) = _setup_two_tenants(
        client, register_user, create_business
    )

    response = client.patch(
        "/api/v1/businesses/current",
        json={"name": "Hijacked"},
        headers={**headers_a, "X-Business-Id": business_b["id"]},
    )
    assert response.status_code == 403


def test_cannot_read_other_tenants_members_or_settings(
    client, register_user, create_business
):
    (headers_a, _), (_, business_b) = _setup_two_tenants(
        client, register_user, create_business
    )
    scoped = {**headers_a, "X-Business-Id": business_b["id"]}

    assert client.get("/api/v1/businesses/current/members", headers=scoped).status_code == 403
    assert client.get("/api/v1/businesses/current/settings", headers=scoped).status_code == 403


def test_cannot_add_member_to_other_tenant(client, register_user, create_business):
    (headers_a, _), (_, business_b) = _setup_two_tenants(
        client, register_user, create_business
    )

    response = client.post(
        "/api/v1/businesses/current/members",
        json={"email": "attacker@example.com", "role": "business_owner"},
        headers={**headers_a, "X-Business-Id": business_b["id"]},
    )
    assert response.status_code == 403


def test_business_list_only_contains_own_memberships(
    client, register_user, create_business
):
    headers_a, _ = register_user(email="lister-a@example.com")
    create_business(headers_a, slug="lister-a-biz")

    headers_b, _ = register_user(email="lister-b@example.com")
    create_business(headers_b, slug="lister-b-biz")

    listing_a = client.get("/api/v1/businesses", headers=headers_a)
    assert listing_a.status_code == 200
    slugs_a = {b["slug"] for b in listing_a.json()}
    assert slugs_a == {"lister-a-biz"}
    assert "lister-b-biz" not in slugs_a


def test_non_member_cannot_access_business(client, register_user, create_business):
    _, business_a = _setup_two_tenants(client, register_user, create_business)[0]
    outsider_headers, _ = register_user(email="outsider@example.com")

    response = client.get(
        "/api/v1/businesses/current",
        headers={**outsider_headers, "X-Business-Id": business_a["id"]},
    )
    assert response.status_code == 403
