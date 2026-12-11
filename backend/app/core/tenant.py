"""Multi-tenant access control.

Every tenant-scoped request is resolved through :func:`get_business_context`,
which:

1. Authenticates the caller (JWT bearer token).
2. Reads the *requested* business id from the ``X-Business-Id`` header.
3. Verifies the caller is an active member of that business.
4. Exposes the resolved business, membership and role to the route.

The client-supplied business id is therefore never trusted on its own.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.account import Business, BusinessMember, User
from app.models.enums import UserRole

bearer_scheme = HTTPBearer(auto_error=False)

_CREDENTIALS_ERROR = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the authenticated user from the bearer token."""
    if credentials is None or not credentials.credentials:
        raise _CREDENTIALS_ERROR
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = payload.get("sub")
        if not user_id:
            raise _CREDENTIALS_ERROR
        user_uuid = uuid.UUID(user_id)
    except (ValueError, TypeError, PyJWTError):
        raise _CREDENTIALS_ERROR from None

    user = db.get(User, user_uuid)
    if user is None or not user.is_active:
        raise _CREDENTIALS_ERROR
    return user


def get_platform_admin(user: User = Depends(get_current_user)) -> User:
    """Require the caller to be a platform administrator."""
    if not user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator privileges required",
        )
    return user


@dataclass(slots=True)
class BusinessContext:
    """Resolved tenant context for the current request."""

    user: User
    business: Business
    membership: BusinessMember
    role: UserRole

    @property
    def business_id(self) -> uuid.UUID:
        return self.business.id

    @property
    def is_owner(self) -> bool:
        return self.role == UserRole.BUSINESS_OWNER


def get_business_context(
    x_business_id: str | None = Header(default=None, alias="X-Business-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessContext:
    """Resolve and authorise the active business for the current user."""
    if not x_business_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing X-Business-Id header",
        )
    try:
        business_uuid = uuid.UUID(x_business_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid X-Business-Id header",
        )

    membership = db.execute(
        select(BusinessMember).where(
            BusinessMember.business_id == business_uuid,
            BusinessMember.user_id == user.id,
        )
    ).scalar_one_or_none()

    if membership is None:
        # Do not leak whether the business exists.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this business",
        )

    business = db.get(Business, business_uuid)
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this business",
        )

    return BusinessContext(
        user=user,
        business=business,
        membership=membership,
        role=membership.role,
    )


def require_owner(
    context: BusinessContext = Depends(get_business_context),
) -> BusinessContext:
    """Require the caller to be the owner (or a platform admin) of the business."""
    if context.role != UserRole.BUSINESS_OWNER and not context.user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Business owner privileges required",
        )
    return context
