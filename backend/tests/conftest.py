"""Shared pytest fixtures.

Tests run against a dedicated PostgreSQL database (``<db>_test`` by default)
created automatically from the configured credentials. PostgreSQL is required
because the schema uses ``JSONB`` and ``Uuid`` types.
"""

from __future__ import annotations

import os
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models import Base


def _ensure_database(url, test_db: str) -> None:
    """Create the test database if it does not yet exist."""
    try:
        conn = psycopg.connect(
            host=url.host,
            port=url.port or 5432,
            user=url.username,
            password=url.password,
            dbname="postgres",
            autocommit=True,
        )
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        raise RuntimeError(
            "PostgreSQL is not reachable. Start it with `docker compose up -d db`."
        ) from exc
    with conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (test_db,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{test_db}"')


@pytest.fixture(scope="session")
def engine():
    url = make_url(settings.database_url)
    test_db = os.environ.get("TEST_DB_NAME", f"{url.database}_test")
    _ensure_database(url, test_db)
    test_url = url.set(database=test_db)
    eng = create_engine(test_url, pool_pre_ping=True, future=True)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    table_names = ", ".join(f'"{t.name}"' for t in reversed(Base.metadata.sorted_tables))
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {table_names} RESTART IDENTITY CASCADE"))
    TestSession = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    session = TestSession()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db: Session):
    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def register_user(client: TestClient):
    """Factory that registers a user and returns (headers, user_payload)."""

    def _register(
        email: str | None = None,
        password: str = "Password123",
        full_name: str = "Test User",
        organization_name: str | None = None,
    ) -> tuple[dict[str, str], dict]:
        email = email or f"user-{uuid.uuid4().hex[:8]}@example.com"
        payload = {
            "email": email,
            "password": password,
            "full_name": full_name,
        }
        if organization_name:
            payload["organization_name"] = organization_name
        response = client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 201, response.text
        body = response.json()
        return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]

    return _register


@pytest.fixture()
def create_business(client: TestClient):
    """Factory that creates a business for the given auth headers."""

    def _create(headers: dict[str, str], name: str = "Test Business", **overrides):
        payload = {
            "name": name,
            "slug": overrides.pop("slug", f"test-biz-{uuid.uuid4().hex[:6]}"),
            "timezone": "UTC",
            **overrides,
        }
        response = client.post("/api/v1/businesses", json=payload, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()

    return _create
