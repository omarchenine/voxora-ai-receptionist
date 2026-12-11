"""Conversation-state and duplicate-response scenarios.

The voice test revealed a receptionist that repeated an old clarification and
re-asked for a service the caller had already chosen. Those bugs are conversation
*state* bugs, so these tests target the deterministic state machine
(:mod:`app.ai.booking_state`), the engine that hydrates it
(:func:`app.ai.agent.run_turn`) and the voice socket that tags every reply with
the turn it answers.

What is asserted here only ever relies on real backend behaviour: real services,
real availability and a real booking in the database. The model is a script, so a
pass means *the engine* remembered, resolved and moved forward — not that a
language model behaved.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.ai.booking_state import (
    BookingPhase,
    BookingSession,
    OfferedSlot,
    build_state_summary,
    extract_requested_day,
    is_flexible_time,
    resolve_service,
    resolve_slot_choice,
    state_store,
)
from app.models.account import Business
from tests.test_agent import (
    PUBLIC,
    TENANT,
    ScriptedLLM,
    _chat,
    _next_open_day,
    _use_llm,
    say,
    tool,
)
from tests.test_voice import FakeSTT, FakeTTS, _first, _read_until, _use_voice


@pytest.fixture(autouse=True)
def _clean_booking_state():
    """The store is process-wide; keep one test's working memory out of the next."""
    state_store.reset()
    yield
    state_store.reset()


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
class _StubService:
    """Just enough of a Service for the pure matcher."""

    def __init__(self, name: str) -> None:
        self.id = name.lower().replace(" ", "-")
        self.name = name
        self.active = True


def _dental_suite(client, register_user, create_business, *, email: str, slug: str):
    """A published dental practice: Consultation + Dental Cleaning, one dentist."""
    headers, _ = register_user(email=email, organization_name="Dental Org")
    business = create_business(headers, name="Bright Smile Dental", slug=slug, category="dental")
    scope = {**headers, "X-Business-Id": business["id"]}
    publish = client.patch(f"{TENANT}", json={"public_booking_enabled": True}, headers=scope)
    assert publish.status_code == 200, publish.text
    consultation = client.post(
        f"{TENANT}/services",
        json={"name": "Consultation", "duration_minutes": 30, "price": 50},
        headers=scope,
    ).json()
    cleaning = client.post(
        f"{TENANT}/services",
        json={"name": "Dental Cleaning", "duration_minutes": 30, "price": 80},
        headers=scope,
    ).json()
    staff = client.post(
        f"{TENANT}/staff",
        json={
            "name": "Dr Lee",
            "title": "Dentist",
            "service_ids": [consultation["id"], cleaning["id"]],
        },
        headers=scope,
    ).json()
    return {
        "headers": headers,
        "scope": scope,
        "slug": slug,
        "consultation": consultation,
        "cleaning": cleaning,
        "staff": staff,
    }


def _session(conversation_id) -> BookingSession | None:
    return state_store.get(str(conversation_id))


# --------------------------------------------------------------------------- #
# §2  "Any time" is a real preference, not an unclear request
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "phrase",
    [
        "Any time.",
        "I'm flexible.",
        "Whenever.",
        "Whenever you have something.",
        "The earliest available.",
        "Find me a slot.",
        "Any available appointment.",
        "I don't mind what time.",
        "as soon as possible",
        "no preference",
    ],
)
def test_flexible_phrasings_are_recognised(phrase):
    assert is_flexible_time(phrase) is True


@pytest.mark.parametrize(
    "phrase",
    ["any time after 5", "any time between 10 and 12", "10:30", "let's do 2pm"],
)
def test_a_concrete_time_is_not_flexible(phrase):
    """"Any time after 5" names a real window and must not be read as flexibility."""
    assert is_flexible_time(phrase) is False


def test_spoken_days_are_resolved_deterministically():
    today = date(2026, 6, 1)  # a Monday
    assert extract_requested_day("Find me a slot today.", today) == today
    assert extract_requested_day("Actually, tomorrow would be better.", today) == today + timedelta(days=1)
    assert extract_requested_day("the day after tomorrow please", today) == today + timedelta(days=2)
    assert extract_requested_day("in 3 days", today) == today + timedelta(days=3)
    assert extract_requested_day("next friday works", today) == today + timedelta(days=4)
    assert extract_requested_day("sometime next week", today) is None


# --------------------------------------------------------------------------- #
# §3  Service matching against the real service list
# --------------------------------------------------------------------------- #
def test_consultation_resolves_to_the_configured_service():
    services = [_StubService("Consultation"), _StubService("Dental Cleaning"), _StubService("General Checkup")]
    match, ambiguous = resolve_service("I'd like a consultation please", services)
    assert match is not None and match.name == "Consultation"
    assert ambiguous == []


@pytest.mark.parametrize(
    ("phrase", "service_names", "expected"),
    [
        ("General checkup", ["Consultation", "Dental Cleaning", "General Checkup"], "General Checkup"),
        # A symptom with no dedicated assessment service lands on the consultation.
        ("my tooth hurts", ["Consultation", "Dental Cleaning"], "Consultation"),
        ("a cleaning", ["Consultation", "Dental Cleaning"], "Dental Cleaning"),
    ],
)
def test_vague_and_symptom_phrases_pick_a_sensible_service(phrase, service_names, expected):
    services = [_StubService(name) for name in service_names]
    match, ambiguous = resolve_service(phrase, services)
    assert ambiguous == [], f"{phrase} should be unambiguous here"
    assert match is not None and match.name == expected, phrase


def test_genuinely_ambiguous_service_is_flagged_not_guessed():
    services = [_StubService("Dental Cleaning"), _StubService("Cleaning")]
    match, ambiguous = resolve_service("cleaning", services)
    assert match is None
    assert {service.name for service in ambiguous} == {"Dental Cleaning", "Cleaning"}


def test_an_unknown_service_matches_nothing():
    match, ambiguous = resolve_service("alpaca grooming", [_StubService("Consultation")])
    assert match is None and ambiguous == []


# --------------------------------------------------------------------------- #
# §6  Selecting one of the offered times
# --------------------------------------------------------------------------- #
def _offered() -> list[OfferedSlot]:
    return [
        OfferedSlot(index=1, start_at_local="2026-06-01T10:30:00", local="Monday 01 June at 10:30"),
        OfferedSlot(index=2, start_at_local="2026-06-01T11:15:00", local="Monday 01 June at 11:15"),
        OfferedSlot(index=3, start_at_local="2026-06-01T12:00:00", local="Monday 01 June at 12:00"),
    ]


@pytest.mark.parametrize(
    ("phrase", "index"),
    [
        ("The first one.", 1),
        ("The second one.", 2),
        ("11:15", 2),
        ("12:00 please", 3),
        ("The last one.", 3),
        ("The earliest one.", 1),
        ("A little later.", 2),
    ],
)
def test_a_spoken_choice_maps_to_the_exact_offered_slot(phrase, index):
    choice = resolve_slot_choice(phrase, _offered())
    assert choice is not None and choice.index == index, phrase


def test_a_choice_of_something_never_offered_is_not_guessed():
    assert resolve_slot_choice("4:30", _offered()) is None
    assert resolve_slot_choice("whatever", _offered()) is None


# --------------------------------------------------------------------------- #
# §5  Phase transitions only ever move forward
# --------------------------------------------------------------------------- #
def test_phase_never_moves_backwards_without_a_reason():
    session = BookingSession()
    session.advance(BookingPhase.COLLECT_DATE)
    assert session.phase is BookingPhase.COLLECT_DATE
    session.advance(BookingPhase.IDENTIFY_SERVICE)  # an earlier phase
    assert session.phase is BookingPhase.COLLECT_DATE


def test_session_round_trips_through_a_dict():
    session = BookingSession(
        phase=BookingPhase.COLLECT_CUSTOMER_DETAILS,
        service_id="s1",
        service_name="Consultation",
        requested_date="2026-06-01",
        time_preference="flexible",
        offered_slots=_offered(),
        selected_slot=_offered()[1],
    )
    restored = BookingSession.from_dict(session.to_dict())
    assert restored.phase is BookingPhase.COLLECT_CUSTOMER_DETAILS
    assert restored.service_name == "Consultation"
    assert [slot.index for slot in restored.offered_slots] == [1, 2, 3]
    assert restored.selected_slot is not None and restored.selected_slot.index == 2


def test_state_summary_lists_everything_already_known():
    session = BookingSession(
        service_name="Consultation",
        requested_date="2026-06-01",
        time_preference="flexible",
        offered_slots=_offered(),
        selected_slot=_offered()[1],
    )
    summary = build_state_summary(session)
    assert "service = Consultation" in summary
    assert "requested date = 2026-06-01" in summary
    assert "flexible" in summary
    assert "caller chose" in summary
    assert "do NOT ask again" in summary


def test_state_summary_is_empty_until_something_is_known():
    assert build_state_summary(BookingSession()) == ""
    assert build_state_summary(None) == ""


# --------------------------------------------------------------------------- #
# The per-conversation store
# --------------------------------------------------------------------------- #
def test_state_store_keeps_and_evicts_working_memory():
    from app.ai.booking_state import BookingStateStore

    store = BookingStateStore(max_entries=2)
    store.ensure("a").service_id = "s1"
    store.ensure("b")
    assert store.get("a").service_id == "s1"
    store.ensure("c")  # evicts the least recently used ("b")
    assert store.get("b") is None
    assert store.get("a") is not None
    store.clear("a")
    assert store.get("a") is None


# --------------------------------------------------------------------------- #
# §4  The engine remembers the service and never sends an empty argument
# --------------------------------------------------------------------------- #
def test_engine_remembers_the_chosen_service_and_tells_the_model(
    client, register_user, create_business
):
    """The caller's own words select the service; the model is told, so it can
    never ask "which service?" a second time."""
    _dental_suite(client, register_user, create_business, email="cs01@example.com", slug="cs01")
    llm = ScriptedLLM(say("Absolutely. When would you like to come in?"))
    _use_llm(llm)

    body = _chat(client, "cs01", "A consultation.").json()

    session = _session(body["conversation_id"])
    assert session is not None and session.service_name == "Consultation"
    # And the model was handed the fact (before it decided what to say).
    assert "service = Consultation" in llm.calls[0][0]["content"]


def test_check_availability_reuses_the_remembered_service(client, db, register_user, create_business):
    """A dropped ``service_id`` must not become "I still need the service id"."""
    from app.ai import registry
    from app.ai.tools import ToolContext
    from app.models.enums import ToolCallStatus

    suite = _dental_suite(client, register_user, create_business, email="cs02@example.com", slug="cs02")
    business = db.execute(select(Business).where(Business.slug == "cs02")).scalar_one()
    day = _next_open_day()

    session = BookingSession(service_id=suite["consultation"]["id"], service_name="Consultation")
    ctx = ToolContext(db=db, business=business, session=session)
    outcome = registry.execute(ctx, "check_availability", {"date": day.isoformat()})

    assert outcome.status == ToolCallStatus.SUCCESS, outcome.error
    assert outcome.result["service"] == "Consultation"
    assert outcome.result["slots"]
    # The tool wrote the result back into the shared state.
    assert session.offered_slots and session.requested_date == day.isoformat()


def test_flexible_request_records_today_without_asking_again(client, register_user, create_business):
    """"Find me a slot today" fixes the day and the preference in Python — no
    further "which day / what time?" question is needed."""
    _dental_suite(client, register_user, create_business, email="cs03@example.com", slug="cs03")
    llm = ScriptedLLM(say("Of course, let me take a look."))
    _use_llm(llm)
    today = datetime.now().date()

    body = _chat(client, "cs03", "I need a consultation today. Any time is fine.").json()

    session = _session(body["conversation_id"])
    assert session is not None
    assert session.service_name == "Consultation"
    assert session.requested_date == today.isoformat()
    assert session.time_preference == "flexible"


def test_two_turns_use_one_model_request_each(client, register_user, create_business):
    """Duplicate LLM requests are the root of duplicate replies: one turn in,
    one (or, with a tool, a handful) model request out — never a replay."""
    _dental_suite(client, register_user, create_business, email="cs04@example.com", slug="cs04")

    plain = ScriptedLLM(say("Hello! How can I help?"))
    _use_llm(plain)
    _chat(client, "cs04", "Hello")
    assert len(plain.calls) == 1

    with_tool = ScriptedLLM(tool("get_services"), say("We offer a Consultation and a Cleaning."))
    _use_llm(with_tool)
    _chat(client, "cs04", "What do you offer?")
    assert len(with_tool.calls) == 2  # one to choose the tool, one to phrase the answer


# --------------------------------------------------------------------------- #
# §9  The exact failed conversation, end to end, on real availability
# --------------------------------------------------------------------------- #
def test_scenario_the_failed_conversation_now_moves_forward(
    client, register_user, create_business
):
    suite = _dental_suite(client, register_user, create_business, email="cs09@example.com", slug="cs09")
    day = _next_open_day()

    _use_llm(ScriptedLLM(say("Of course! What would you like to book?")))
    first = _chat(client, "cs09", "Hello, I'd like to book an appointment.").json()
    conversation_id = first["conversation_id"]
    assert conversation_id

    _use_llm(ScriptedLLM(say("Absolutely. When would you like to come in?")))
    _chat(client, "cs09", "A consultation.", conversation_id=conversation_id)

    _use_llm(ScriptedLLM(say("Sure! Would you prefer today or another day?")))
    _chat(client, "cs09", "Any time.", conversation_id=conversation_id)

    # "Find me a slot today" must trigger a real availability check. The model
    # drops the service id (as a small model does); the engine remembers it.
    offered_llm = ScriptedLLM(
        tool("check_availability", date=day.isoformat()),
        say("I have a few times available. Which works best for you?"),
    )
    _use_llm(offered_llm)
    _chat(client, "cs09", "Find me a slot today.", conversation_id=conversation_id)

    session = _session(conversation_id)
    assert session is not None
    assert len(session.offered_slots) >= 3, "the engine must remember what it offered"
    chosen = session.offered_slots[1]  # the second one
    # Every offered time is a real slot from the backend, not a fabrication.
    real = client.get(
        f"{PUBLIC}/businesses/cs09/availability",
        params={"service_id": suite["consultation"]["id"], "from_date": day.isoformat()},
    ).json()
    real_times = {datetime.fromisoformat(slot["start_at"]).strftime("%H:%M") for slot in real}
    assert chosen.start_at_local[11:16] in real_times

    # "The second one" is mapped to the exact slot, not re-asked.
    _use_llm(ScriptedLLM(say("Perfect. May I have your name, please?")))
    _chat(client, "cs09", "The second one.", conversation_id=conversation_id)
    session = _session(conversation_id)
    assert session is not None and session.selected_slot is not None
    assert session.selected_slot.index == 2

    # Collect the only missing detail, then book — with the model passing no ids
    # at all, because everything is already remembered.
    booking_llm = ScriptedLLM(
        tool("create_customer", name="Mona Lee", phone="+15550123"),
        tool("create_appointment"),
        say("You're all booked. See you then!"),
    )
    _use_llm(booking_llm)
    final = _chat(
        client,
        "cs09",
        "My name is Mona Lee and my number is 555-0123.",
        conversation_id=conversation_id,
    ).json()

    created = final["tool_calls"][-1]["result"]
    assert created["success"] is True, created
    assert created["service"] == "Consultation"
    assert created["customer_name"] == "Mona Lee"
    assert created["staff"] == "Dr Lee"
    # The booked wall-clock time is exactly the slot the caller picked.
    booked = datetime.fromisoformat(created["start_at"])
    assert booked.strftime("%H:%M") == chosen.start_at_local[11:16]

    # The booking is genuinely in the database.
    listing = client.get(f"{TENANT}/appointments", headers=suite["scope"]).json()
    assert [a["id"] for a in listing] == [created["appointment_id"]]


def test_changing_the_day_discards_the_previously_offered_slots(
    client, register_user, create_business
):
    """"Actually, tomorrow would be better" resets the offer instead of replaying it."""
    _dental_suite(client, register_user, create_business, email="cs10@example.com", slug="cs10")
    day = _next_open_day()

    _use_llm(ScriptedLLM(say("When would you like to come in?")))
    body = _chat(client, "cs10", "A consultation.", conversation_id=None).json()
    conversation_id = body["conversation_id"]

    _use_llm(ScriptedLLM(tool("check_availability", date=day.isoformat()), say("Here are the times.")))
    _chat(client, "cs10", "Any time.", conversation_id=conversation_id)
    assert _session(conversation_id).offered_slots

    _use_llm(ScriptedLLM(say("Of course — let me look at tomorrow.")))
    _chat(client, "cs10", "Actually, tomorrow would be better.", conversation_id=conversation_id)
    session = _session(conversation_id)
    assert session.offered_slots == [] and session.selected_slot is None
    assert session.requested_date == (datetime.now().date() + timedelta(days=1)).isoformat()


# --------------------------------------------------------------------------- #
# The engine survives a lost model context (history disabled / voice call)
# --------------------------------------------------------------------------- #
def test_booking_state_survives_between_turns_without_persisted_history(
    db, client, register_user, create_business
):
    """The voice channel keys state to the live call, so a dropped service id is
    still resolvable even when nothing is written to the conversation history."""
    from app.ai.agent import run_turn

    suite = _dental_suite(client, register_user, create_business, email="cs11@example.com", slug="cs11")
    business = db.execute(select(Business).where(Business.slug == "cs11")).scalar_one()
    day = _next_open_day()
    key = "live-call-cs11"

    asyncio.run(
        run_turn(
            db,
            business,
            user_text="A consultation.",
            llm=ScriptedLLM(say("Of course.")),
            persist=False,
            session_key=key,
        )
    )
    assert state_store.get(key).service_id == suite["consultation"]["id"]

    asyncio.run(
        run_turn(
            db,
            business,
            user_text="Any time.",
            llm=ScriptedLLM(say("Let me check.")),
            persist=False,
            session_key=key,
        )
    )
    session = state_store.get(key)
    assert session.time_preference == "flexible"
    assert session.service_name == "Consultation"


# --------------------------------------------------------------------------- #
# §1 / §8  Every voice turn is processed exactly once and tagged for the client
# --------------------------------------------------------------------------- #
def test_voice_turn_is_processed_exactly_once(client, register_user, create_business):
    _dental_suite(client, register_user, create_business, email="cs12@example.com", slug="cs12")
    stt = FakeSTT(text="Hello")
    _use_voice(stt, FakeTTS())
    llm = ScriptedLLM(say("Hi there!"))
    _use_llm(llm)

    with client.websocket_connect(f"{PUBLIC}/businesses/cs12/voice") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(b"one utterance")
        messages = _read_until(ws, {"done"})

    assert len(stt.calls) == 1, "one utterance must be transcribed once"
    assert len(llm.calls) == 1, "one utterance must reach the model once"
    assert len([m for m in messages if m["type"] == "done"]) == 1


def test_every_voice_message_is_tagged_with_one_turn_id(
    client, register_user, create_business
):
    """The client can discard a stale reply because each one names its turn."""
    _dental_suite(client, register_user, create_business, email="cs13@example.com", slug="cs13")
    _use_voice(FakeSTT(text="What time do you open?"), FakeTTS())
    _use_llm(ScriptedLLM(say("We open at nine.")))

    with client.websocket_connect(f"{PUBLIC}/businesses/cs13/voice") as ws:
        assert ws.receive_json() == {"type": "ready"}
        ws.send_bytes(b"audio")
        messages = _read_until(ws, {"done"})

    ids = {message.get("turn_id") for message in messages}
    assert None not in ids, "every reply must carry the turn it answers"
    assert len(ids) == 1, "one utterance belongs to exactly one turn"


def test_consecutive_voice_turns_get_distinct_ids(client, register_user, create_business):
    """A newer turn can never be mistaken for — or overwritten by — an older one."""
    _dental_suite(client, register_user, create_business, email="cs14@example.com", slug="cs14")
    _use_voice(FakeSTT(text="Hello"), FakeTTS())
    _use_llm(ScriptedLLM(say("Hi!"), say("Hello again!")))

    with client.websocket_connect(f"{PUBLIC}/businesses/cs14/voice") as ws:
        ws.receive_json()
        ws.send_bytes(b"first")
        first = _first(_read_until(ws, {"done"}), "done")["turn_id"]
        ws.send_bytes(b"second")
        second = _first(_read_until(ws, {"done"}), "done")["turn_id"]

    assert first and second and first != second
