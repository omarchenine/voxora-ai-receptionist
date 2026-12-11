"""Pydantic schemas for VOXORA."""

from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserRead
from app.schemas.business import (
    BusinessCreate,
    BusinessMemberCreate,
    BusinessMemberRead,
    BusinessRead,
    BusinessSettingsRead,
    BusinessSettingsUpdate,
    BusinessUpdate,
    OrganizationRead,
)
from app.schemas.service import ServiceCreate, ServiceRead, ServiceUpdate
from app.schemas.schedule import (
    BusinessHolidayCreate,
    BusinessHolidayRead,
    ScheduleExceptionCreate,
    ScheduleExceptionRead,
)
from app.schemas.customer import CustomerCreate, CustomerRead
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentRead,
    AppointmentReschedule,
    AppointmentUpdate,
    AvailabilitySlotRead,
)
from app.schemas.public import (
    PublicAppointmentRead,
    PublicAvailabilitySlot,
    PublicBookingCreate,
    PublicBusinessRead,
    PublicServiceRead,
    PublicStaffRead,
)
from app.schemas.staff import (
    BusinessHoursRead,
    BusinessHoursUpsert,
    StaffAvailabilityRead,
    StaffAvailabilityUpsert,
    StaffCreate,
    StaffRead,
    StaffUpdate,
)

__all__ = [
    "RegisterRequest",
    "LoginRequest",
    "TokenResponse",
    "UserRead",
    "OrganizationRead",
    "BusinessCreate",
    "BusinessUpdate",
    "BusinessRead",
    "BusinessSettingsRead",
    "BusinessSettingsUpdate",
    "BusinessMemberCreate",
    "BusinessMemberRead",
    "ServiceCreate",
    "ServiceUpdate",
    "ServiceRead",
    "StaffCreate",
    "StaffUpdate",
    "StaffRead",
    "StaffAvailabilityUpsert",
    "StaffAvailabilityRead",
    "BusinessHoursUpsert",
    "BusinessHoursRead",
    "BusinessHolidayCreate",
    "BusinessHolidayRead",
    "ScheduleExceptionCreate",
    "ScheduleExceptionRead",
    "CustomerCreate",
    "CustomerRead",
    "AppointmentCreate",
    "AppointmentRead",
    "AppointmentUpdate",
    "AppointmentReschedule",
    "AvailabilitySlotRead",
    "PublicBusinessRead",
    "PublicServiceRead",
    "PublicStaffRead",
    "PublicAvailabilitySlot",
    "PublicBookingCreate",
    "PublicAppointmentRead",
]
