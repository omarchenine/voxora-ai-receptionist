"""The twelve typed agent tools.

Every tool:

* validates its arguments,
* operates strictly inside the already-resolved business context (tenant
  isolation is enforced by construction — no tool accepts a business id),
* returns a structured result,
* converts any failure into a *customer-safe* error message (never an internal
  traceback, SQL error or secret),
* is logged as an :class:`~app.models.conversation.AgentToolCall` trace by the
  runner.

The model may *choose* a tool, but the business rules live in the deterministic
booking engine (:mod:`app.services.booking_service`) — the agent can never
double-book or book outside opening hours.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Business
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.enums import AppointmentSource, ConversationStatus
from app.models.scheduling import Service, StaffMember, StaffService
from app.ai.booking_state import (
    BookingPhase,
    BookingSession,
    OfferedSlot,
    resolve_service,
)
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentReschedule,
)
from app.services import booking_service, catalog_service, knowledge_service
from app.services.availability_service import (
    business_zone,
    compute_day_slots,
    to_local,
)

UTC = timezone.utc


class ToolError(Exception):
    """A tool failure whose message is safe to show to a customer."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class ToolContext:
    """Everything a tool needs — and nothing more."""

    db: Session
    business: Business
    conversation: Conversation | None = None
    customer: Customer | None = None
    source: AppointmentSource = AppointmentSource.AI_CHAT
    state: dict[str, Any] = field(default_factory=dict)
    #: Cross-turn working memory for this call. The engine hydrates it from the
    #: store before a turn and saves it after, so a forgetful model can never
    #: lose the chosen service, the requested day or the offered slots.
    session: BookingSession | None = None


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _require(args: dict[str, Any], key: str) -> Any:
    value = args.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ToolError(f"I still need the {key.replace('_', ' ')} for that.")
    return value


def _as_uuid(value: Any, field_name: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        raise ToolError(f"I did not recognise the {field_name.replace('_', ' ')}.") from None


#: Stand-in values a small local model reaches for when it has not actually asked
#: the caller. Treating them as missing keeps a placeholder out of the calendar.
_PLACEHOLDER_VALUES = {
    "unknown",
    "n/a",
    "na",
    "none",
    "null",
    "tbd",
    "tba",
    "customer",
    "customer name",
    "your name",
    "name",
    "the customer",
    "test",
    "abc",
}


def _looks_like_placeholder(value: str | None) -> bool:
    """True when a value is blank or an obvious stand-in the model invented."""
    if not value or not value.strip():
        return True
    return value.strip().strip(".").lower() in _PLACEHOLDER_VALUES


def _clean_customer_name(value: Any) -> str:
    """Return a real customer name, refusing invented placeholders."""
    name = str(value).strip() if value else ""
    if _looks_like_placeholder(name) or len(name) < 2:
        raise ToolError("Could I take the name for the booking, please?")
    return name


def _clean_contact(phone: Any, email: Any) -> tuple[str | None, str | None]:
    """Drop invented phone/email values and insist on at least one real one."""
    cleaned_phone = str(phone).strip() if phone else None
    cleaned_email = str(email).strip() if email else None
    if cleaned_phone and (
        _looks_like_placeholder(cleaned_phone) or len(re.sub(r"\D", "", cleaned_phone)) < 4
    ):
        cleaned_phone = None
    if cleaned_email and (
        _looks_like_placeholder(cleaned_email) or "@" not in cleaned_email
    ):
        cleaned_email = None
    if not cleaned_phone and not cleaned_email:
        raise ToolError("I still need a phone number or email to confirm the booking.")
    return cleaned_phone, cleaned_email


def _parse_local_datetime(business: Business, value: Any) -> datetime:
    """Parse an ISO string into an aware UTC datetime.

    A naive value is interpreted in the business's local timezone.
    """
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            raise ToolError("I could not understand that date and time.") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=business_zone(business))
    return parsed.astimezone(UTC)


#: Spoken day names a caller uses far more often than an ISO date.
_RELATIVE_DAYS = {"today": 0, "tonight": 0, "tomorrow": 1}
_WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


def _resolve_relative_day(business: Business, text: str) -> date | None:
    """Resolve "today"/"tomorrow"/"next Friday" against the business's local date.

    Small local models are unreliable at date arithmetic; resolving the words
    here keeps a spoken request accurate instead of trusting the model to work
    out what "tomorrow" means.
    """
    today = datetime.now(tz=business_zone(business)).date()
    cleaned = " ".join(text.strip().lower().split())
    if cleaned.startswith("the "):
        cleaned = cleaned[4:]
    if cleaned in _RELATIVE_DAYS:
        return today + timedelta(days=_RELATIVE_DAYS[cleaned])
    if cleaned == "day after tomorrow":
        return today + timedelta(days=2)
    match = re.fullmatch(r"in (\d{1,2}) days?", cleaned)
    if match:
        return today + timedelta(days=int(match.group(1)))
    match = re.fullmatch(r"(?:next |this |coming )?(" + "|".join(_WEEKDAYS) + ")", cleaned)
    if match:
        ahead = (_WEEKDAYS.index(match.group(1)) - today.weekday()) % 7
        if ahead == 0 and cleaned.startswith("next"):
            ahead = 7
        return today + timedelta(days=ahead)
    return None


def _parse_date(business: Business, value: Any) -> date:
    """Parse an ISO date, or a spoken one ("tomorrow", "next Friday")."""
    text = str(value).strip()
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    resolved = _resolve_relative_day(business, text)
    if resolved is not None:
        return resolved
    raise ToolError("I could not understand that date.") from None


#: Spoken parts of the day, used when a caller gives a range without exact times
#: ("tomorrow morning"). Mapped to a local time window and applied to real slots.
_PERIOD_WINDOWS: dict[str, tuple[time, time]] = {
    "morning": (time(0, 0), time(12, 0)),
    "afternoon": (time(12, 0), time(17, 0)),
    "evening": (time(17, 0), time(23, 59)),
    "night": (time(17, 0), time(23, 59)),
    "asap": (time(0, 0), time(23, 59)),
}


def _parse_time_of_day(value: Any) -> time | None:
    """Parse a spoken clock time such as "10", "10:30", "10am" or "2:15 PM"."""
    if value is None:
        return None
    text = str(value).strip().lower().replace(".", "")
    if not text:
        return None
    match = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text)
    if not match:
        raise ToolError("I could not understand that time.")
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = match.group(3)
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ToolError("I could not understand that time.")
    return time(hour, minute)


def _resolve_time_window(args: dict[str, Any]) -> tuple[time | None, time | None]:
    """Turn the caller's preferred time into a local (from, to) window.

    Explicit ``time_from``/``time_to`` win; otherwise a spoken ``period`` such as
    "morning" is widened to its window. No preference means no filtering.
    """
    if args.get("time_from") or args.get("time_to"):
        return (
            _parse_time_of_day(args.get("time_from")),
            _parse_time_of_day(args.get("time_to")),
        )
    period = str(args.get("period") or "").strip().lower()
    if period in _PERIOD_WINDOWS:
        return _PERIOD_WINDOWS[period]
    return None, None


def _within_window(
    local_time: time, window_from: time | None, window_to: time | None
) -> bool:
    """Whether a local wall-clock time falls inside the caller's window (inclusive)."""
    if window_from is not None and local_time < window_from:
        return False
    if window_to is not None and local_time > window_to:
        return False
    return True


def _service_or_error(ctx: ToolContext, service_id: Any) -> Service:
    service = catalog_service.get_service(
        ctx.db, ctx.business.id, _as_uuid(service_id, "service")
    )
    if not service.active:
        raise ToolError("That service is not currently available for booking.")
    return service


def _active_services(ctx: ToolContext) -> list[Service]:
    return [s for s in catalog_service.list_services(ctx.db, ctx.business.id) if s.active]


def _resolve_service_arg(ctx: ToolContext, args: dict[str, Any]) -> Service:
    """Resolve the service a tool should act on, robustly.

    The model normally passes an exact ``service_id``. When it instead passes a
    spoken name ("consultation", "haircut"), or omits the argument entirely
    because the caller already chose a service earlier in the call, we resolve
    it deterministically: first against this business's real services, then
    against the remembered choice. We never invent a service, and a genuinely
    ambiguous name is refused so the model can ask one short question.
    """
    raw = args.get("service_id") or args.get("service_name") or args.get("query")
    if isinstance(raw, str) and raw.strip():
        text = raw.strip()
        try:
            return _service_or_error(ctx, text)
        except (ToolError, HTTPException):
            pass
        match, ambiguous = resolve_service(text, _active_services(ctx))
        if match is not None:
            return match
        if ambiguous:
            names = ", ".join(option.name for option in ambiguous)
            raise ToolError(f"Which one would you like: {names}?")
    if ctx.session is not None and ctx.session.service_id:
        return _service_or_error(ctx, ctx.session.service_id)
    raise ToolError("I still need the service id for that.")


def _describe_window(window_from: time | None, window_to: time | None) -> str:
    """A short human label for a remembered time preference."""
    if window_from is not None and window_to is not None:
        return f"{window_from.strftime('%H:%M')}-{window_to.strftime('%H:%M')}"
    if window_from is not None:
        return f"after {window_from.strftime('%H:%M')}"
    if window_to is not None:
        return f"before {window_to.strftime('%H:%M')}"
    return "flexible"


def _appointment_payload(db: Session, appointment) -> dict[str, Any]:
    row = booking_service.resolve_read_fields(db, [appointment])[0]
    business = db.get(Business, appointment.business_id)
    return {
        "appointment_id": str(row["id"]),
        "service": row["service_name"],
        "staff": row["staff_name"],
        "start_at": row["start_at"].isoformat(),
        "end_at": row["end_at"].isoformat(),
        "local_start": to_local(business, row["start_at"]).strftime("%A %d %B %Y at %H:%M"),
        "status": row["status"].value,
        "customer_name": row["customer_name"],
    }


# --------------------------------------------------------------------------- #
# Tools
# --------------------------------------------------------------------------- #
def get_business_information(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from app.ai.context import describe_hours

    business = ctx.business
    return {
        "success": True,
        "name": business.name,
        "category": business.category,
        "description": business.description,
        "address": business.address,
        "phone": business.phone,
        "email": business.email,
        "website": business.website,
        "timezone": business.timezone,
        "opening_hours": describe_hours(ctx.db, business),
    }


def get_services(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    services = [
        s
        for s in catalog_service.list_services(ctx.db, ctx.business.id)
        if s.active
    ]
    query = (args.get("query") or "").strip().lower()
    if query:
        services = [s for s in services if query in s.name.lower()]
    return {
        "success": True,
        "services": [
            {
                "service_id": str(s.id),
                "name": s.name,
                "description": s.description,
                "duration_minutes": s.duration_minutes,
                "price": float(s.price),
                "currency": s.currency,
            }
            for s in services
        ],
    }


def get_service_details(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    service: Service | None = None
    if args.get("service_id"):
        service = _service_or_error(ctx, args["service_id"])
    elif args.get("name"):
        wanted = str(args["name"]).strip().lower()
        service = next(
            (
                s
                for s in catalog_service.list_services(ctx.db, ctx.business.id)
                if s.active and s.name.lower() == wanted
            ),
            None,
        )
        if service is None:
            service = next(
                (
                    s
                    for s in catalog_service.list_services(ctx.db, ctx.business.id)
                    if s.active and wanted in s.name.lower()
                ),
                None,
            )
        if service is None:
            raise ToolError("I could not find a service with that name.")
    else:
        raise ToolError("Which service would you like details about?")

    return {
        "success": True,
        "service": {
            "service_id": str(service.id),
            "name": service.name,
            "description": service.description,
            "duration_minutes": service.duration_minutes,
            "price": float(service.price),
            "currency": service.currency,
        },
    }


def get_staff(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    service_id = args.get("service_id")
    staff = [
        member
        for member in catalog_service.list_staff(ctx.db, ctx.business.id)
        if member.active
    ]
    if service_id:
        wanted = _as_uuid(service_id, "service")
        eligible = set(
            ctx.db.execute(
                select(StaffService.staff_id).where(StaffService.service_id == wanted)
            ).scalars()
        )
        staff = [member for member in staff if member.id in eligible]
    if not staff and not service_id:
        return {"success": True, "staff": [], "note": "The business books at business level."}
    return {
        "success": True,
        "staff": [
            {
                "staff_id": str(member.id),
                "name": member.name,
                "title": member.title,
            }
            for member in staff
        ],
    }


def check_availability(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    # The service is resolved from the model's argument, or, when the model drops
    # it, from the service the caller already chose this call — so we never send
    # an empty required argument or lose the selected service between turns.
    service = _resolve_service_arg(ctx, args)
    staff_id = _as_uuid(args["staff_id"], "staff member") if args.get("staff_id") else None
    start_day = _parse_date(ctx.business, _require(args, "date"))
    days = int(args.get("days") or 1)
    days = max(1, min(days, 14))
    window_from, window_to = _resolve_time_window(args)

    slots = []
    for offset in range(days):
        slots.extend(
            compute_day_slots(
                ctx.db, ctx.business, service, start_day + timedelta(days=offset), staff_id
            )
        )

    if window_from is not None or window_to is not None:
        slots = [
            slot
            for slot in slots
            if _within_window(
                to_local(ctx.business, slot.start_at).time(), window_from, window_to
            )
        ]

    limit = int(args.get("limit") or 12)
    slots = slots[: max(1, min(limit, 40))]
    payloads = [
        {
            # A stable 1-based position, so "the second one" is unambiguous.
            "index": position,
            # Business-local so the model copies a wall-clock time it will not
            # mangle; a naive "start_at_local" is also offered because small
            # local models tend to drop or invent a UTC offset.
            "start_at": to_local(ctx.business, slot.start_at).isoformat(),
            "start_at_local": to_local(ctx.business, slot.start_at).strftime(
                "%Y-%m-%dT%H:%M:%S"
            ),
            "local": to_local(ctx.business, slot.start_at).strftime("%A %d %B at %H:%M"),
            "staff_id": str(slot.staff_id) if slot.staff_id else None,
            "staff_name": slot.staff_name,
        }
        for position, slot in enumerate(slots, start=1)
    ]

    # Remember the booking context so a forgetful model can never lose the
    # service, the day or the times we just offered.
    session = ctx.session
    if session is not None:
        session.service_id = str(service.id)
        session.service_name = service.name
        session.requested_date = start_day.isoformat()
        if window_from is not None or window_to is not None:
            session.time_preference = _describe_window(window_from, window_to)
        elif not session.time_preference:
            session.time_preference = "flexible"
        session.reset_booking_choice()
        session.offered_slots = [
            OfferedSlot(
                index=item["index"],
                start_at_local=item["start_at_local"],
                local=item["local"],
                staff_id=item["staff_id"],
                staff_name=item["staff_name"],
            )
            for item in payloads
        ]
        session.advance(BookingPhase.OFFER_SLOTS)

    return {
        "success": True,
        "service": service.name,
        "timezone": ctx.business.timezone,
        # Stated so the model can tell the caller when nothing matched the window
        # it asked for, and can widen the search instead of repeating itself.
        "matched_preference": window_from is not None or window_to is not None,
        "slots": payloads,
    }


def create_customer(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    name = _clean_customer_name(_require(args, "name"))
    phone, email = _clean_contact(args.get("phone"), args.get("email"))
    customer = booking_service.resolve_customer(
        ctx.db, ctx.business.id, name=name, phone=phone, email=email
    )
    ctx.customer = customer
    ctx.state["customer_id"] = str(customer.id)
    # Remember the caller's details so the model never asks for them again.
    if ctx.session is not None:
        ctx.session.customer_name = customer.name
        ctx.session.customer_phone = customer.phone
        ctx.session.customer_email = customer.email
        ctx.session.advance(BookingPhase.CONFIRM_BOOKING)
    return {
        "success": True,
        "customer_id": str(customer.id),
        "name": customer.name,
        "phone": customer.phone,
        "email": customer.email,
    }


def create_appointment(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    session = ctx.session
    service = _resolve_service_arg(ctx, args)

    # Fall back to the remembered choice when the model drops the time it was
    # given, so a confirmed slot is not lost between the offer and the booking.
    start_value = args.get("start_at")
    if not (isinstance(start_value, str) and start_value.strip()):
        if session is not None and session.selected_slot is not None:
            start_value = session.selected_slot.start_at_local
    start_at = _parse_local_datetime(ctx.business, _require({"start_at": start_value}, "start_at"))

    name_value = args.get("customer_name")
    if not (isinstance(name_value, str) and name_value.strip()):
        name_value = session.customer_name if session is not None else None
    customer_name = _clean_customer_name(_require({"customer_name": name_value}, "customer_name"))

    phone_value = args.get("customer_phone") or (
        session.customer_phone if session is not None else None
    )
    email_value = args.get("customer_email") or (
        session.customer_email if session is not None else None
    )
    customer_phone, customer_email = _clean_contact(phone_value, email_value)

    staff_id = None
    if args.get("staff_id"):
        staff_id = _as_uuid(args["staff_id"], "staff member")
    elif session is not None and session.selected_slot is not None and session.selected_slot.staff_id:
        staff_id = _as_uuid(session.selected_slot.staff_id, "staff member")

    try:
        appointment = booking_service.create_appointment(
            ctx.db,
            ctx.business,
            None,
            AppointmentCreate(
                service_id=service.id,
                staff_id=staff_id,
                start_at=start_at,
                customer_name=customer_name,
                customer_phone=customer_phone,
                customer_email=customer_email,
                notes=args.get("notes") or None,
            ),
            source=ctx.source,
        )
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from None

    ctx.state["appointment_id"] = str(appointment.id)
    if session is not None:
        session.appointment_id = str(appointment.id)
        session.advance(BookingPhase.BOOKING_COMPLETE)
    payload = _appointment_payload(ctx.db, appointment)
    payload["success"] = True
    return payload


def get_appointment(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    appointment_id = _as_uuid(_require(args, "appointment_id"), "booking reference")
    try:
        appointment = booking_service.get_appointment(ctx.db, ctx.business.id, appointment_id)
    except HTTPException:
        raise ToolError(
            "I could not find a booking with that reference for this business."
        ) from None
    payload = _appointment_payload(ctx.db, appointment)
    payload["success"] = True
    return payload


def reschedule_appointment(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    appointment_id = _as_uuid(_require(args, "appointment_id"), "booking reference")
    start_at = _parse_local_datetime(ctx.business, _require(args, "start_at"))
    staff_id = _as_uuid(args["staff_id"], "staff member") if args.get("staff_id") else None
    try:
        appointment = booking_service.reschedule_appointment(
            ctx.db,
            ctx.business,
            None,
            appointment_id,
            AppointmentReschedule(start_at=start_at, staff_id=staff_id),
        )
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from None
    ctx.state["appointment_id"] = str(appointment.id)
    payload = _appointment_payload(ctx.db, appointment)
    payload["success"] = True
    return payload


def cancel_appointment(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    appointment_id = _as_uuid(_require(args, "appointment_id"), "booking reference")
    try:
        appointment = booking_service.cancel_appointment(
            ctx.db, ctx.business, None, appointment_id
        )
    except HTTPException:
        raise ToolError(
            "I could not find a booking with that reference for this business."
        ) from None
    payload = _appointment_payload(ctx.db, appointment)
    payload["success"] = True
    payload["note"] = "The appointment is cancelled."
    return payload


def search_business_knowledge(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    query = str(_require(args, "query"))
    documents = knowledge_service.search(ctx.db, ctx.business.id, query, limit=5)
    return {
        "success": True,
        "results": [
            {
                "title": doc.title,
                "category": doc.category.value,
                "content": doc.content,
            }
            for doc in documents
        ],
        "found": bool(documents),
    }


def request_human_followup(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    reason = str(_require(args, "reason")).strip()
    name = (args.get("customer_name") or "").strip() or None
    phone = (args.get("customer_phone") or "").strip() or None
    email = (args.get("customer_email") or "").strip() or None

    if customer_record := (ctx.customer):
        name = name or customer_record.name
        phone = phone or customer_record.phone
        email = email or customer_record.email

    if name and (phone or email):
        ctx.customer = booking_service.resolve_customer(
            ctx.db, ctx.business.id, name=name, phone=phone, email=email
        )
        if ctx.conversation is not None:
            ctx.conversation.customer_id = ctx.customer.id
            ctx.db.commit()

    reference = str(ctx.conversation.id) if ctx.conversation else None
    if ctx.conversation is not None:
        ctx.conversation.summary = f"Needs human follow-up: {reason}"
        ctx.conversation.status = ConversationStatus.ESCALATED
        ctx.db.commit()

    ctx.state["escalated"] = True
    return {
        "success": True,
        "escalated": True,
        "reason": reason,
        "reference": reference,
        "note": "A member of the team will follow up with the customer.",
    }


# --------------------------------------------------------------------------- #
# Tool registry
# --------------------------------------------------------------------------- #
@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[ToolContext, dict[str, Any]], dict[str, Any]]


def _obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
    }


TOOLS: list[Tool] = [
    Tool(
        name="get_business_information",
        description="Get the business name, description, address, contact details, category and opening hours.",
        parameters=_obj({}),
        handler=get_business_information,
    ),
    Tool(
        name="get_services",
        description="List the services the business offers, with prices and durations. Optionally filter by name.",
        parameters=_obj({"query": {"type": "string", "description": "Optional name filter"}}),
        handler=get_services,
    ),
    Tool(
        name="get_service_details",
        description="Get details (price, duration, description) for one service, by id or exact name.",
        parameters=_obj(
            {
                "service_id": {"type": "string", "description": "Service id"},
                "name": {"type": "string", "description": "Service name"},
            }
        ),
        handler=get_service_details,
    ),
    Tool(
        name="get_staff",
        description="List the team members, optionally only those who can perform a given service.",
        parameters=_obj({"service_id": {"type": "string", "description": "Filter by service id"}}),
        handler=get_staff,
    ),
    Tool(
        name="check_availability",
        description=(
            "Return the real bookable appointment slots for a service from a given "
            "local date, optionally narrowed to the caller's preferred time. Always "
            "call this before offering a time; never guess slots."
        ),
        parameters=_obj(
            {
                "service_id": {"type": "string"},
                "date": {
                    "type": "string",
                    "description": (
                        "Start date in YYYY-MM-DD (business local time). Spoken "
                        "days are also accepted: today, tomorrow, or a weekday."
                    ),
                },
                "time_from": {
                    "type": "string",
                    "description": (
                        "Earliest local time the caller wants, e.g. '10:00' or '10am'. "
                        "Use for 'between 10 and 12'."
                    ),
                },
                "time_to": {
                    "type": "string",
                    "description": (
                        "Latest local time the caller wants, e.g. '12:00' or '12pm'."
                    ),
                },
                "period": {
                    "type": "string",
                    "description": (
                        "Use only when the caller names a part of the day instead of "
                        "exact times: morning, afternoon or evening."
                    ),
                },
                "days": {"type": "integer", "description": "How many days to search (1-14)"},
                "staff_id": {"type": "string", "description": "Optional preferred staff member"},
                "limit": {"type": "integer", "description": "Max slots to return"},
            },
            ["service_id", "date"],
        ),
        handler=check_availability,
    ),
    Tool(
        name="create_customer",
        description="Save a customer's contact details. Requires a name and a phone number or email.",
        parameters=_obj(
            {
                "name": {"type": "string"},
                "phone": {"type": "string"},
                "email": {"type": "string"},
            },
            ["name"],
        ),
        handler=create_customer,
    ),
    Tool(
        name="create_appointment",
        description="Book an appointment. Only call after confirming service, staff, time and customer details with the customer.",
        parameters=_obj(
            {
                "service_id": {"type": "string"},
                "start_at": {
                    "type": "string",
                    "description": (
                        "Business-local start time in ISO 8601, e.g. "
                        "2026-12-12T10:00:00. Copy the exact start_at_local value "
                        "returned by check_availability; never add a timezone "
                        "offset or change the wall-clock time."
                    ),
                },
                "staff_id": {"type": "string"},
                "customer_name": {"type": "string"},
                "customer_phone": {"type": "string"},
                "customer_email": {"type": "string"},
                "notes": {"type": "string"},
            },
            ["service_id", "start_at", "customer_name"],
        ),
        handler=create_appointment,
    ),
    Tool(
        name="get_appointment",
        description="Look up an existing appointment by its booking reference.",
        parameters=_obj({"appointment_id": {"type": "string"}}, ["appointment_id"]),
        handler=get_appointment,
    ),
    Tool(
        name="reschedule_appointment",
        description="Move an existing appointment to a new time (and optionally a new staff member).",
        parameters=_obj(
            {
                "appointment_id": {"type": "string"},
                "start_at": {
                    "type": "string",
                    "description": (
                        "New business-local start time in ISO 8601, e.g. "
                        "2026-12-12T10:00:00, copied from check_availability. No "
                        "timezone offset, and the wall-clock time must be unchanged."
                    ),
                },
                "staff_id": {"type": "string"},
            },
            ["appointment_id", "start_at"],
        ),
        handler=reschedule_appointment,
    ),
    Tool(
        name="cancel_appointment",
        description="Cancel an existing appointment by its booking reference.",
        parameters=_obj({"appointment_id": {"type": "string"}}, ["appointment_id"]),
        handler=cancel_appointment,
    ),
    Tool(
        name="search_business_knowledge",
        description="Search the business's own knowledge base (FAQs, policies, preparation and cancellation rules).",
        parameters=_obj({"query": {"type": "string"}}, ["query"]),
        handler=search_business_knowledge,
    ),
    Tool(
        name="request_human_followup",
        description="Escalate to a human when the request is outside the receptionist's remit, unsafe, or the customer asks for it.",
        parameters=_obj(
            {
                "reason": {"type": "string"},
                "customer_name": {"type": "string"},
                "customer_phone": {"type": "string"},
                "customer_email": {"type": "string"},
            },
            ["reason"],
        ),
        handler=request_human_followup,
    ),
]
