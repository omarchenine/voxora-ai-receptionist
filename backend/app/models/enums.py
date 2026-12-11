"""Enumerations shared across models and schemas.

Stored as VARCHAR with a CHECK constraint (``native_enum=False``) to keep
migrations simple and portable.
"""

from __future__ import annotations

import enum


class UserRole(str, enum.Enum):
    PLATFORM_ADMIN = "platform_admin"
    BUSINESS_OWNER = "business_owner"
    BUSINESS_STAFF = "business_staff"


class BusinessStatus(str, enum.Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUSPENDED = "suspended"


class AppointmentStatus(str, enum.Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    NO_SHOW = "no_show"


class AppointmentSource(str, enum.Enum):
    WEB_MANUAL = "web_manual"
    PUBLIC_BOOKING = "public_booking"
    AI_VOICE = "ai_voice"
    AI_CHAT = "ai_chat"
    PHONE = "phone"


class ConversationChannel(str, enum.Enum):
    BROWSER_VOICE = "browser_voice"
    WEB_CHAT = "web_chat"
    PHONE = "phone"


class ConversationStatus(str, enum.Enum):
    ACTIVE = "active"
    ENDED = "ended"
    ESCALATED = "escalated"


class MessageRole(str, enum.Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"


class ToolCallStatus(str, enum.Enum):
    SUCCESS = "success"
    ERROR = "error"


class KnowledgeCategory(str, enum.Enum):
    FAQ = "faq"
    POLICY = "policy"
    SERVICE_INFO = "service_info"
    PREPARATION = "preparation"
    CANCELLATION = "cancellation"
    OTHER = "other"


class CallDirection(str, enum.Enum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class CallStatus(str, enum.Enum):
    RINGING = "ringing"
    ACTIVE = "active"
    ENDED = "ended"
    FAILED = "failed"
