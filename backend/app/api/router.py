"""Top-level API router aggregating all route modules."""

from fastapi import APIRouter

from app.api.routes import (
    admin,
    agent,
    appointments,
    auth,
    businesses,
    conversations,
    health,
    knowledge,
    public,
    schedule,
    services,
    staff,
    telephony,
    voice,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(businesses.router, prefix="/businesses", tags=["businesses"])
api_router.include_router(
    services.router, prefix="/businesses/current/services", tags=["services"]
)
api_router.include_router(
    staff.router, prefix="/businesses/current/staff", tags=["staff"]
)
api_router.include_router(
    schedule.router, prefix="/businesses/current/schedule", tags=["schedule"]
)
api_router.include_router(
    appointments.router, prefix="/businesses/current/appointments", tags=["appointments"]
)
api_router.include_router(
    knowledge.router, prefix="/businesses/current/knowledge", tags=["knowledge"]
)
api_router.include_router(
    conversations.router,
    prefix="/businesses/current/conversations",
    tags=["conversations"],
)
api_router.include_router(public.router, prefix="/public", tags=["public"])
api_router.include_router(agent.router, prefix="/public", tags=["agent"])
api_router.include_router(voice.router, prefix="/public", tags=["voice"])
api_router.include_router(telephony.router, prefix="/telephony", tags=["telephony"])
api_router.include_router(
    telephony.tenant_router,
    prefix="/businesses/current/telephony",
    tags=["telephony"],
)
api_router.include_router(admin.admin_router, prefix="/admin", tags=["admin"])
api_router.include_router(
    admin.analytics_router,
    prefix="/businesses/current",
    tags=["analytics"],
)
