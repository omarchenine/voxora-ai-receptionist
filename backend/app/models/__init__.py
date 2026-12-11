"""SQLAlchemy models for VOXORA.

Importing this package registers every model on ``Base.metadata`` so that
Alembic autogenerate and ``Base.metadata.create_all`` see the full schema.
"""

from app.models.account import (
    Business,
    BusinessMember,
    BusinessSettings,
    Organization,
    User,
)
from app.models.audit import AuditLog
from app.models.base import Base
from app.models.conversation import AgentToolCall, Conversation, ConversationMessage
from app.models.customer import Appointment, Customer
from app.models.enums import (
    AppointmentSource,
    AppointmentStatus,
    BusinessStatus,
    CallDirection,
    CallStatus,
    ConversationChannel,
    ConversationStatus,
    KnowledgeCategory,
    MessageRole,
    ToolCallStatus,
    UserRole,
)
from app.models.knowledge import KnowledgeDocument
from app.models.scheduling import (
    BusinessHoliday,
    BusinessHours,
    ScheduleException,
    Service,
    StaffAvailability,
    StaffMember,
    StaffService,
)
from app.models.telephony import CallSession, PhoneNumber

__all__ = [
    "Base",
    "User",
    "Organization",
    "Business",
    "BusinessMember",
    "BusinessSettings",
    "Service",
    "StaffMember",
    "StaffService",
    "BusinessHours",
    "StaffAvailability",
    "BusinessHoliday",
    "ScheduleException",
    "Customer",
    "Appointment",
    "Conversation",
    "ConversationMessage",
    "AgentToolCall",
    "KnowledgeDocument",
    "AuditLog",
    "PhoneNumber",
    "CallSession",
    # enums
    "UserRole",
    "BusinessStatus",
    "AppointmentStatus",
    "AppointmentSource",
    "ConversationChannel",
    "ConversationStatus",
    "MessageRole",
    "ToolCallStatus",
    "KnowledgeCategory",
    "CallDirection",
    "CallStatus",
]
