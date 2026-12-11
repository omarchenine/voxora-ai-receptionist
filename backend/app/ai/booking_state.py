"""Deterministic booking state machine for the shared agent engine.

The model is *not* trusted to remember the booking across turns. A small local
model forgets which service was chosen, re-asks a question the caller already
answered and offers the same list of times twice. This module keeps that state
explicitly, in plain Python, keyed to the live conversation, so the engine can:

* remember the resolved service, the requested date and the time preference,
* know which slots were offered and which one the caller picked,
* tell the model what it already knows (so it never asks again),
* keep the conversation moving forward instead of looping.

Nothing here calls a model or the database: every function is pure and unit
testable. The tool layer (:mod:`app.ai.tools`) writes state; the engine
(:mod:`app.ai.agent`) hydrates it and injects a short summary into the prompt.
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Any, Iterable, Sequence


class BookingPhase(str, Enum):
    """Where the conversation is in the booking flow."""

    GREETING = "greeting"
    UNDERSTAND_REQUEST = "understand_request"
    IDENTIFY_SERVICE = "identify_service"
    COLLECT_DATE = "collect_date"
    CHECK_AVAILABILITY = "check_availability"
    OFFER_SLOTS = "offer_slots"
    WAIT_FOR_SLOT_SELECTION = "wait_for_slot_selection"
    COLLECT_CUSTOMER_DETAILS = "collect_customer_details"
    CONFIRM_BOOKING = "confirm_booking"
    CREATE_BOOKING = "create_booking"
    BOOKING_COMPLETE = "booking_complete"
    HUMAN_FOLLOWUP = "human_followup"


#: The order the phases advance in. Used to guarantee we never move backwards
#: without a reason (a caller changing their mind is handled explicitly).
_PHASE_ORDER: dict[BookingPhase, int] = {
    phase: index for index, phase in enumerate(BookingPhase)
}


@dataclass
class OfferedSlot:
    """One slot the receptionist offered, remembered so a choice can be mapped."""

    index: int
    start_at_local: str
    local: str
    staff_id: str | None = None
    staff_name: str | None = None


@dataclass
class BookingSession:
    """Everything remembered about one caller's booking so far."""

    phase: BookingPhase = BookingPhase.GREETING
    service_id: str | None = None
    service_name: str | None = None
    requested_date: str | None = None  # side-effect free ISO date (YYYY-MM-DD)
    #: "flexible" when the caller said any time works, else the spoken window.
    time_preference: str | None = None
    offered_slots: list[OfferedSlot] = field(default_factory=list)
    selected_slot: OfferedSlot | None = None
    customer_name: str | None = None
    customer_phone: str | None = None
    customer_email: str | None = None
    appointment_id: str | None = None
    escalated: bool = False

    # -- serialisation ----------------------------------------------------- #
    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["phase"] = self.phase.value
        data["selected_slot"] = (
            asdict(self.selected_slot) if self.selected_slot else None
        )
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BookingSession":
        payload = dict(data or {})
        raw_slots = payload.pop("offered_slots", [])
        raw_selected = payload.pop("selected_slot", None)
        phase = payload.pop("phase", BookingPhase.GREETING.value)
        session = cls(**{k: v for k, v in payload.items() if k in cls.__dataclass_fields__})
        try:
            session.phase = BookingPhase(phase)
        except ValueError:
            session.phase = BookingPhase.GREETING
        session.offered_slots = [
            OfferedSlot(**slot) for slot in (raw_slots or []) if isinstance(slot, dict)
        ]
        if isinstance(raw_selected, dict):
            session.selected_slot = OfferedSlot(**raw_selected)
        return session

    # -- transitions ------------------------------------------------------- #
    def advance(self, phase: BookingPhase) -> None:
        """Move forward to ``phase``; never silently move backwards.

        A caller may legitimately change service or date, but that is done by
        setting the field directly, not by rewinding the phase. Advancing only
        ever goes forward, so the flow cannot get stuck repeating an old step.
        """
        if _PHASE_ORDER[phase] >= _PHASE_ORDER[self.phase]:
            self.phase = phase

    def reset_booking_choice(self) -> None:
        """Forget the offered/selected slots (used when the caller changes tack)."""
        self.offered_slots = []
        self.selected_slot = None

    # -- convenience ------------------------------------------------------- #
    @property
    def has_service(self) -> bool:
        return bool(self.service_id)

    @property
    def has_when(self) -> bool:
        return bool(self.requested_date or self.time_preference)


# --------------------------------------------------------------------------- #
# Flexible / affirmative phrasing
# --------------------------------------------------------------------------- #
#: Caller phrasings that mean "I do not mind which time" — a valid preference,
#: not an unclear request. Kept deliberately tight so we never misread an actual
#: time ("any time after 5") as blanket flexibility.
_FLEXIBLE_PATTERNS = (
    r"\bany ?time\b",
    r"\bany ?times?\b",
    r"\bwhenever\b",
    r"\bwhat ?ever\b",
    r"\bany ?(?:available|slot|appointment|time ?slot)s?\b",
    r"\bi(?:'m| am) flexible\b",
    r"\bflexible\b",
    r"\bdoes ?n'?t matter\b",
    r"\bdon'?t mind\b",
    r"\bdo not mind\b",
    r"\bno preference\b",
    r"\bup to you\b",
    r"\bwhatever works\b",
    r"\bwhenever you\b",
    r"\bthe earliest\b",
    r"\bearliest available\b",
    r"\bas soon as possible\b",
    r"\basap\b",
    r"\bfind me a slot\b",
    r"\bjust find\b",
    r"\bsoonest\b",
)

#: Phrases that negate flexibility — "any time" is *not* meant when the caller
#: also names a concrete clock time ("any time after 3", "any time tomorrow").
_FLEXIBLE_EXCLUSIONS = (
    r"\bafter\b",
    r"\bbefore\b",
    r"\bbetween\b",
    r"\bfrom \d",
    r"\buntil\b",
    r"\btill\b",
    r"\bat \d",
    r"\b\d{1,2}(?::\d{2})\b",
)


def is_flexible_time(text: str) -> bool:
    """True when the caller is saying they have no particular time in mind."""
    if not text:
        return False
    lowered = text.strip().lower()
    if not any(re.search(pattern, lowered) for pattern in _FLEXIBLE_PATTERNS):
        return False
    # A window such as "any time after 5" is a real preference, not flexibility.
    if any(re.search(pattern, lowered) for pattern in _FLEXIBLE_EXCLUSIONS):
        return False
    return True


_AFFIRMATION = re.compile(
    r"\b(?:yes|yeah|yep|yup|sure|ok|okay|please|go ahead|that works|works for me|"
    r"sounds good|perfect|great|correct|confirm|do it|book it|that'?s fine|fine)\b"
)
_NEGATION = re.compile(r"\b(?:no|nope|not|don'?t|cancel|neither|no thanks|another)\b")


def is_affirmation(text: str) -> bool:
    return bool(text) and bool(_AFFIRMATION.search(text.lower()))


def is_negation(text: str) -> bool:
    return bool(text) and bool(_NEGATION.search(text.lower()))


# --------------------------------------------------------------------------- #
# Spoken days inside a sentence
# --------------------------------------------------------------------------- #
_WEEKDAY_NAMES = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
_WEEKDAY_RE = re.compile(
    r"\b(next|this|coming)?\s*(" + "|".join(_WEEKDAY_NAMES) + r")\b"
)


def extract_requested_day(text: str, today: date) -> date | None:
    """Find a spoken day *inside* a sentence and resolve it to a local date.

    Unlike the tool argument parser (which expects a bare date), this scans free
    speech such as "find me a slot today" or "actually, tomorrow would be
    better", so the engine can record the requested day without trusting the
    model to do the arithmetic. Returns ``None`` when no day is named.
    """
    if not text:
        return None
    lowered = text.lower()
    if re.search(r"\bday after tomorrow\b", lowered):
        return today + timedelta(days=2)
    match = re.search(r"\bin (\d{1,2}) days?\b", lowered)
    if match:
        return today + timedelta(days=int(match.group(1)))
    if re.search(r"\btomorrow\b", lowered):
        return today + timedelta(days=1)
    if re.search(r"\btoday\b|\btonight\b", lowered):
        return today
    match = _WEEKDAY_RE.search(lowered)
    if match:
        name = match.group(2)
        ahead = (_WEEKDAY_NAMES.index(name) - today.weekday()) % 7
        if ahead == 0 and (match.group(1) or "") == "next":
            ahead = 7
        return today + timedelta(days=ahead)
    return None


# --------------------------------------------------------------------------- #
# Service matching
# --------------------------------------------------------------------------- #
#: Caller words → the canonical token a service name is likely to use.
_SERVICE_SYNONYMS: dict[str, str] = {
    "haircut": "hair",
    "cut": "hair",
    "trim": "hair",
    "checkup": "check",
    "check": "check",
    "check-up": "check",
    "consult": "consult",
    "consultation": "consult",
    "clean": "clean",
    "cleaning": "clean",
    "wash": "clean",
    "service": "service",
    "appointment": "appointment",
    "inspection": "inspect",
    "inspect": "inspect",
    "oil": "oil",
    "tyre": "tire",
    "tire": "tire",
    "wheel": "tire",
    "beard": "beard",
    "shave": "beard",
}

#: Symptom / vague words that mean "some kind of appointment" rather than a
#: specific service. When present we steer to a general assessment service.
_SYMPTOM_WORDS = {
    "hurt",
    "hurts",
    "pain",
    "painful",
    "ache",
    "aching",
    "broke",
    "broken",
    "swollen",
    "swelling",
    "bleeding",
    "emergency",
    "problem",
    "issue",
}
#: Service-name keywords that satisfy a vague/symptom request, most specific first.
_ASSESSMENT_KEYWORDS = ("consult", "check", "assessment", "examination", "exam", "appointment")

_WORD_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def _canonical(token: str) -> str:
    return _SERVICE_SYNONYMS.get(token, token)


@dataclass
class ServiceMatch:
    """A scored match between a caller's words and a configured service."""

    service: Any  # an app.models.scheduling.Service (duck-typed: .id, .name)
    score: int


def score_services(query: str, services: Sequence[Any]) -> list[ServiceMatch]:
    """Rank configured services against what the caller said.

    Pure token/alias matching — no embeddings, no paid service. A service scores
    on its name tokens overlapping the caller's words (after synonym folding),
    with a bonus when the whole phrase is contained in the name or vice versa.
    """
    phrase = (query or "").strip().lower()
    if not phrase:
        return []
    phrase_tokens = {_canonical(tok) for tok in _tokens(phrase)}
    if not phrase_tokens:
        return []
    symptom = bool(phrase_tokens & _SYMPTOM_WORDS)

    results: list[ServiceMatch] = []
    for service in services:
        name = (service.name or "")
        name_lower = name.lower()
        name_tokens = {_canonical(tok) for tok in _tokens(name)}
        score = 0
        if phrase in name_lower or name_lower in phrase:
            score += 4
        shared = phrase_tokens & name_tokens
        score += 2 * len(shared)
        # A vague symptom request favours a general assessment service.
        if symptom and any(key in name_lower for key in _ASSESSMENT_KEYWORDS):
            score += 3
        if score:
            results.append(ServiceMatch(service=service, score=score))
    results.sort(key=lambda match: match.score, reverse=True)
    return results


def resolve_service(query: str, services: Sequence[Any]) -> tuple[Any | None, list[Any]]:
    """Resolve a caller's words to one service.

    Returns ``(service, ambiguous)``:
    * ``(service, [])`` when exactly one service clearly fits,
    * ``(None, [a, b])`` when several services tie (ask one short question),
    * ``(None, [])`` when nothing fits.
    """
    matches = score_services(query, services)
    if not matches:
        return None, []
    best = matches[0].score
    tied = [m.service for m in matches if m.score == best]
    if len(tied) == 1:
        return tied[0], []
    return None, tied


# --------------------------------------------------------------------------- #
# Slot selection
# --------------------------------------------------------------------------- #
#: Ordered so a specific ordinal wins over the generic "one"/"two"/"three":
#: in "the second one", "second" is the caller's choice, not "one".
_ORDINALS: dict[str, int] = {
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "last": -1,
    "final": -1,
    "one": 1,
    "two": 2,
    "three": 3,
}
_TIME_RE = re.compile(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\b")


def _slot_minutes(slot: OfferedSlot) -> int | None:
    """Minutes past midnight of an offered slot, read from its stored ISO value."""
    try:
        _, _, time_part = slot.start_at_local.partition("T")
        hour, minute = time_part.split(":")[:2]
        return int(hour) * 60 + int(minute)
    except (ValueError, AttributeError):
        return None


def resolve_slot_choice(
    text: str, offered: Iterable[OfferedSlot]
) -> OfferedSlot | None:
    """Map what the caller said to one of the slots we actually offered.

    Understands "the first one", "the second", "the last one", an explicit time
    ("11:15"), and "a little later" / "later" relative to the previous pick.
    Returns ``None`` when nothing matches, so the caller can be asked again
    rather than booked into a fabricated time.
    """
    slots = list(offered)
    if not slots or not text:
        return None
    lowered = text.strip().lower()
    by_index = {slot.index: slot for slot in slots}

    for word, position in _ORDINALS.items():
        if re.search(rf"\b{re.escape(word)}\b", lowered):
            if position == -1:
                return slots[-1]
            if position in by_index:
                return by_index[position]

    # "a little later" / "later" / "the later one" → the next offered slot up.
    if re.search(r"\blater\b", lowered) and "first" not in lowered:
        return slots[1] if len(slots) > 1 else slots[0]
    if re.search(r"\bearlier\b|\bearliest\b", lowered):
        return slots[0]

    # An explicit clock time, matched against what was offered.
    match = _TIME_RE.search(lowered)
    if match:
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)
        meridiem = match.group(3)
        if meridiem == "pm" and hour < 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        wanted = hour * 60 + minute
        for slot in slots:
            if _slot_minutes(slot) == wanted:
                return slot
    return None


# --------------------------------------------------------------------------- #
# Prompt-facing summary
# --------------------------------------------------------------------------- #
def build_state_summary(session: BookingSession | None) -> str:
    """A short, factual summary of what is already known.

    Injected into the prompt so the model never re-asks for something listed
    here and never claims to have done something that has not happened.
    """
    if session is None:
        return ""
    facts: list[str] = []
    if session.service_name:
        facts.append(f"service = {session.service_name}")
    if session.requested_date:
        facts.append(f"requested date = {session.requested_date}")
    if session.time_preference:
        facts.append(
            "time preference = flexible (any time)"
            if session.time_preference == "flexible"
            else f"time preference = {session.time_preference}"
        )
    if session.offered_slots:
        times = ", ".join(slot.local for slot in session.offered_slots)
        facts.append(f"times already offered = {times}")
    if session.selected_slot:
        facts.append(f"caller chose = {session.selected_slot.local}")
    if session.customer_name:
        facts.append(f"caller name = {session.customer_name}")
    if session.customer_phone:
        facts.append("phone number = on file")
    if session.customer_email:
        facts.append("email = on file")
    if not facts:
        return ""
    return (
        "Already known about this booking — do NOT ask again for anything listed "
        "here, and never say you do not have it: " + "; ".join(facts) + "."
    )


# --------------------------------------------------------------------------- #
# Per-conversation store
# --------------------------------------------------------------------------- #
class BookingStateStore:
    """An in-process store of :class:`BookingSession` keyed by conversation.

    State is scoped to the live conversation (the WebSocket session, the phone
    call or the real-time room), which is exactly the lifetime it needs. It is
    not written to the database: it is a working memory, not a record. A bounded
    LRU keeps it from growing without limit.
    """

    def __init__(self, max_entries: int = 2048) -> None:
        self._sessions: "OrderedDict[str, BookingSession]" = OrderedDict()
        self._lock = threading.Lock()
        self._max = max_entries

    def get(self, key: str | None) -> BookingSession | None:
        if not key:
            return None
        with self._lock:
            session = self._sessions.get(key)
            if session is not None:
                self._sessions.move_to_end(key)
            return session

    def ensure(self, key: str | None) -> BookingSession | None:
        """Return the session for ``key``, creating an empty one if needed."""
        if not key:
            return None
        with self._lock:
            session = self._sessions.get(key)
            if session is None:
                session = BookingSession()
                self._sessions[key] = session
            self._sessions.move_to_end(key)
            while len(self._sessions) > self._max:
                self._sessions.popitem(last=False)
            return session

    def save(self, key: str | None, session: BookingSession) -> None:
        if not key:
            return
        with self._lock:
            self._sessions[key] = session
            self._sessions.move_to_end(key)
            while len(self._sessions) > self._max:
                self._sessions.popitem(last=False)

    def clear(self, key: str | None) -> None:
        if not key:
            return
        with self._lock:
            self._sessions.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._sessions.clear()


#: Process-wide store used by the engine and the tools.
state_store = BookingStateStore()


__all__ = [
    "BookingPhase",
    "BookingSession",
    "BookingStateStore",
    "OfferedSlot",
    "ServiceMatch",
    "build_state_summary",
    "extract_requested_day",
    "is_affirmation",
    "is_flexible_time",
    "is_negation",
    "resolve_service",
    "resolve_slot_choice",
    "score_services",
    "state_store",
]
