"""Authentication service: user registration and credential checks."""

from __future__ import annotations

import re

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models.account import Organization, User
from app.schemas.auth import RegisterRequest

_SLUG_SANITIZE_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    slug = _SLUG_SANITIZE_RE.sub("-", value.strip().lower()).strip("-")
    return slug or "org"


def _unique_org_slug(db: Session, base: str) -> str:
    slug = base
    suffix = 1
    while db.execute(
        select(Organization.id).where(Organization.slug == slug)
    ).scalar_one_or_none() is not None:
        suffix += 1
        slug = f"{base}-{suffix}"
    return slug


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.execute(
        select(User).where(User.email == email.lower())
    ).scalar_one_or_none()


def register_user(db: Session, data: RegisterRequest) -> User:
    """Create a new user (and an owning organization) atomically."""
    if get_user_by_email(db, data.email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = User(
        email=data.email.lower(),
        full_name=data.full_name.strip(),
        password_hash=hash_password(data.password),
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
        org_name = (data.organization_name or f"{data.full_name}'s Organization").strip()
        organization = Organization(
            name=org_name,
            slug=_unique_org_slug(db, _slugify(org_name)),
            owner_user_id=user.id,
        )
        db.add(organization)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        ) from None

    db.refresh(user)
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    """Return the user if the credentials are valid, else raise 401."""
    user = get_user_by_email(db, email)
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is disabled",
        )
    return user
