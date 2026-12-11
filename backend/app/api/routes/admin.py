"""Platform administration and business analytics API routes."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.tenant import BusinessContext, get_business_context, get_platform_admin
from app.models.account import User
from app.models.enums import BusinessStatus
from app.schemas.admin import (
    AdminBusinessRead,
    AdminMetricsResponse,
    AdminUserRead,
    AuditLogRead,
    BusinessAnalyticsRead,
)
from app.services import admin_service

admin_router = APIRouter()
analytics_router = APIRouter()


# --- Platform Admin Endpoints ---

@admin_router.get("/metrics", response_model=AdminMetricsResponse)
def get_metrics(
    admin: User = Depends(get_platform_admin),
    db: Session = Depends(get_db),
) -> Any:
    return admin_service.get_platform_metrics(db)


@admin_router.get("/businesses", response_model=list[AdminBusinessRead])
def list_businesses(
    search: str | None = Query(default=None),
    admin: User = Depends(get_platform_admin),
    db: Session = Depends(get_db),
) -> Any:
    return admin_service.list_admin_businesses(db, search=search)


@admin_router.patch("/businesses/{business_id}/status", response_model=AdminBusinessRead)
def update_business_status(
    business_id: uuid.UUID,
    status: BusinessStatus,
    admin: User = Depends(get_platform_admin),
    db: Session = Depends(get_db),
) -> Any:
    business = admin_service.update_business_status(db, admin, business_id, status)
    res = admin_service.list_admin_businesses(db)
    for b in res:
        if b["id"] == business.id:
            return b
    return business


@admin_router.get("/users", response_model=list[AdminUserRead])
def list_users(
    search: str | None = Query(default=None),
    admin: User = Depends(get_platform_admin),
    db: Session = Depends(get_db),
) -> Any:
    return admin_service.list_admin_users(db, search=search)


@admin_router.get("/audit-logs", response_model=list[AuditLogRead])
def list_audit_logs(
    business_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    admin: User = Depends(get_platform_admin),
    db: Session = Depends(get_db),
) -> Any:
    return admin_service.list_audit_logs(db, business_id=business_id, limit=limit)


# --- Tenant Business Analytics Endpoints ---

@analytics_router.get("/analytics", response_model=BusinessAnalyticsRead)
def get_analytics(
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> Any:
    return admin_service.get_business_analytics(db, context.business_id)


@analytics_router.get("/audit-logs", response_model=list[AuditLogRead])
def get_tenant_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    context: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> Any:
    return admin_service.list_audit_logs(db, business_id=context.business_id, limit=limit)
