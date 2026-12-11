"""Agent evaluation scenarios.

These are deterministic tests of the *engine*: a scripted model replays the tool
calls a real LLM would make, and we assert what the backend actually does. The
model is never trusted to invent availability, confirm a booking or bypass a
permission — those are all enforced in Python.

Run the same scenarios against a live Ollama model with::

    VOXORA_LIVE_AGENT=1 .venv/bin/python -m pytest tests/test_agent.py -k live
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.ai.llm import (
    LLMResponse,
    LLMToolCall,
    LLMUnavailableError,
    strip_reasoning,
)
from app.api.routes.agent import get_agent_llm
from app.core.database import get_db
from app.main import app
from app.models.account import Business

PUBLIC = "/api/v1/public"
TENANT = "/api/v1/businesses/current"


# --------------------------------------------------------------------------- #
# Scripted model
# --------------------------------------------------------------------------- #
class ScriptedLLM:
    """A deterministic stand-in for the Ollama client."""

    def __init__(self, *responses: LLMResponse | Exception) -> None:
        self.responses = list(responses)
        self.calls: list[list[dict]] = []

    async def chat(self, messages, tools):  # noqa: ANN001
        self.calls.append(messages)
        if not self.responses:
            return LLMResponse(content="Anything else I can help with?")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def is_available(self):
        return True, None


def tool(tool_name: str, **arguments) -> LLMResponse:
    return LLMResponse(content="", tool_calls=[LLMToolCall(name=tool_name, arguments=arguments)])


def say(text: str) -> LLMResponse:
    return LLMResponse(content=text)


def _use_llm(llm: ScriptedLLM) -> None:
    app.dependency_overrides[get_agent_llm] = lambda: llm


def _next_open_day(offset: int = 2) -> date:
    target = date.today() + timedelta(days=offset)
    while target.weekday() >= 5:
        target += timedelta(days=1)
    return target


def _tenant(headers: dict, business: dict) -> dict:
    return {**headers, "X-Business-Id": business["id"]}


def _suite(client, register_user, create_business, *, email: str, slug: str, category=None):
    """A published business with two services, one staff member and knowledge."""
    headers, _ = register_user(email=email, organization_name="Suite Org")
    business = create_business(
        headers, name="Suite Business", slug=slug, category=category
    )
    scope = _tenant(headers, business)
    publish = client.patch(
        f"{TENANT}", json={"public_booking_enabled": True}, headers=scope
    )
    assert publish.status_code == 200, publish.text

    haircut = client.post(
        f"{TENANT}/services",
        json={"name": "Haircut", "duration_minutes": 30, "price": 25, "currency": "USD"},
        headers=scope,
    ).json()
    beard = client.post(
        f"{TENANT}/services",
        json={"name": "Beard Trim", "duration_minutes": 15, "price": 10},
        headers=scope,
    ).json()
    staff = client.post(
        f"{TENANT}/staff",
        json={"name": "Adam", "title": "Barber", "service_ids": [haircut["id"], beard["id"]]},
        headers=scope,
    ).json()
    client.post(
        f"{TENANT}/knowledge",
        json={
            "title": "Cancellation policy",
            "content": "Please give at least 24 hours notice to cancel without a fee.",
            "category": "cancellation",
        },
        headers=scope,
    )
    client.post(
        f"{TENANT}/knowledge",
        json={
            "title": "Children",
            "content": "We welcome children of all ages; under 12s get a discounted cut.",
            "category": "faq",
        },
        headers=scope,
    )
    return {
        "headers": headers,
        "business": business,
        "scope": scope,
        "slug": slug,
        "haircut": haircut,
        "beard": beard,
        "staff": staff,
    }


def _chat(client, slug: str, message: str, conversation_id: str | None = None):
    payload: dict[str, object] = {"message": message}
    if conversation_id:
        payload["conversation_id"] = conversation_id
    return client.post(f"{PUBLIC}/businesses/{slug}/agent", json=payload)


def _slots(client, slug: str, service_id: str, day: date) -> list[dict]:
    response = client.get(
        f"{PUBLIC}/businesses/{slug}/availability",
        params={"service_id": service_id, "from_date": day.isoformat()},
    )
    assert response.status_code == 200, response.text
    return response.json()


# --------------------------------------------------------------------------- #
# 1-2  Conversation flow and greeting
# --------------------------------------------------------------------------- #
def test_scenario_01_greeting_without_tools(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a01@example.com", slug="a01")
    _use_llm(ScriptedLLM(say("Hi! Welcome to Suite Business. How can I help?")))
    response = _chat(client, "a01", "Hello")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Suite Business" in body["reply"]
    assert body["tool_calls"] == []
    assert body["conversation_id"] is not None


def test_scenario_02_asks_about_services(client, register_user, create_business):
    _suite(client, register_user, create_business, email="a02@example.com", slug="a02")
    _use_llm(ScriptedLLM(tool("get_services"), say("We offer a Haircut for 25 USD and a Beard Trim for 10 USD.")))
    response = _chat(client, "a02", "What services do you have?")
    body = response.json()
    assert response.status_code == 200, response.text
    names = body["tool_calls"][0]["result"]["services"]
    assert {s["name"] for s in names} == {"Haircut", "Beard Trim"}
    assert "Haircut" in body["reply"]


# --------------------------------------------------------------------------- #
# 3  Opening hours
# --------------------------------------------------------------------------- #
def test_scenario_03_asks_about_opening_hours(client, register_user, create_business):
    _suite(client, register_user, create_business, email="a03@example.com", slug="a03")
    _use_llm(
        ScriptedLLM(
            tool("get_business_information"),
            say("We're open Monday to Friday, 9am to 5pm."),
        )
    )
    body = _chat(client, "a03", "What are your opening hours?").json()
    info = body["tool_calls"][0]["result"]
    assert info["success"] is True
    assert any("Monday" in line for line in info["opening_hours"])
    assert any("Saturday: closed" in line for line in info["opening_hours"])


# --------------------------------------------------------------------------- #
# 4  Service details
# --------------------------------------------------------------------------- #
def test_scenario_04_service_details_by_name(client, register_user, create_business):
    _suite(client, register_user, create_business, email="a04@example.com", slug="a04")
    _use_llm(ScriptedLLM(tool("get_service_details", name="Beard Trim"), say("A beard trim is 15 minutes and costs 10 USD.")))
    body = _chat(client, "a04", "How long is a beard trim?").json()
    detail = body["tool_calls"][0]["result"]["service"]
    assert detail["duration_minutes"] == 15
    assert detail["price"] == 10.0


# --------------------------------------------------------------------------- #
# 5  Staff
# --------------------------------------------------------------------------- #
def test_scenario_05_asks_about_staff(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a05@example.com", slug="a05")
    _use_llm(
        ScriptedLLM(
            tool("get_staff", service_id=suite["haircut"]["id"]),
            say("Adam is our barber for haircuts."),
        )
    )
    body = _chat(client, "a05", "Who can cut my hair?").json()
    staff = body["tool_calls"][0]["result"]["staff"]
    assert [s["name"] for s in staff] == ["Adam"]


# --------------------------------------------------------------------------- #
# 6  Availability
# --------------------------------------------------------------------------- #
def test_scenario_06_check_availability(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a06@example.com", slug="a06")
    day = _next_open_day()
    _use_llm(
        ScriptedLLM(
            tool("check_availability", service_id=suite["haircut"]["id"], date=day.isoformat()),
            say("I have several slots — the earliest is at 9am."),
        )
    )
    body = _chat(client, "a06", "What times are free?").json()
    result = body["tool_calls"][0]["result"]
    real = _slots(client, "a06", suite["haircut"]["id"], day)
    assert result["success"] is True
    assert datetime.fromisoformat(result["slots"][0]["start_at"]) == datetime.fromisoformat(
        real[0]["start_at"]
    )
    real_starts = {datetime.fromisoformat(slot["start_at"]) for slot in real}
    assert all(
        datetime.fromisoformat(slot["start_at"]) in real_starts for slot in result["slots"]
    )
    assert len(result["slots"]) == min(len(real), 12)
    # The slot also carries a naive business-local wall clock for the model to copy.
    first = result["slots"][0]
    naive_local = datetime.fromisoformat(first["start_at_local"])
    assert naive_local.tzinfo is None
    aware_local = datetime.fromisoformat(first["start_at"])
    assert naive_local.replace(tzinfo=aware_local.tzinfo) == aware_local


# --------------------------------------------------------------------------- #
# 6b  Availability time windows, indices and vocabulary hints
# --------------------------------------------------------------------------- #
def _tool_context(db, slug: str):
    """A real tool context bound to one tenant, for direct tool tests."""
    from app.ai.tools import ToolContext

    business = db.execute(select(Business).where(Business.slug == slug)).scalar_one()
    return ToolContext(db=db, business=business)


def _run_tool(ctx, name: str, **arguments):
    from app.ai import registry

    return registry.execute(ctx, name, arguments)


def test_check_availability_filters_to_the_requested_time_window(
    client, db, register_user, create_business
):
    """A caller's "between 10 and 12" only ever yields real slots in that window."""
    from datetime import time

    from app.models.enums import ToolCallStatus

    suite = _suite(client, register_user, create_business, email="a26@example.com", slug="a26")
    day = _next_open_day()
    outcome = _run_tool(
        _tool_context(db, "a26"),
        "check_availability",
        service_id=suite["haircut"]["id"],
        date=day.isoformat(),
        time_from="10:00",
        time_to="12:00",
    )
    assert outcome.status == ToolCallStatus.SUCCESS, outcome.error
    result = outcome.result
    assert result["matched_preference"] is True
    assert result["slots"], "expected slots inside 10:00-12:00"
    for slot in result["slots"]:
        local = datetime.fromisoformat(slot["start_at_local"]).time()
        assert time(10, 0) <= local <= time(12, 0)
    # Slots are numbered from 1 so "the second one" is unambiguous.
    assert [s["index"] for s in result["slots"]] == list(range(1, len(result["slots"]) + 1))


def test_check_availability_maps_a_spoken_period_to_a_window(
    client, db, register_user, create_business
):
    """The words "morning"/"afternoon" become a local time window on real slots."""
    from datetime import time

    suite = _suite(client, register_user, create_business, email="a27@example.com", slug="a27")
    day = _next_open_day()
    result = _run_tool(
        _tool_context(db, "a27"),
        "check_availability",
        service_id=suite["haircut"]["id"],
        date=day.isoformat(),
        period="morning",
    ).result
    assert result["matched_preference"] is True
    assert result["slots"]
    assert all(
        datetime.fromisoformat(slot["start_at_local"]).time() < time(12, 0)
        for slot in result["slots"]
    )


def test_check_availability_empty_window_is_reported_honestly(
    client, db, register_user, create_business
):
    """No slots in the window returns an empty, clearly-flagged result - never a guess."""
    suite = _suite(client, register_user, create_business, email="a28@example.com", slug="a28")
    day = _next_open_day()
    result = _run_tool(
        _tool_context(db, "a28"),
        "check_availability",
        service_id=suite["haircut"]["id"],
        date=day.isoformat(),
        time_from="03:00",
        time_to="04:00",
    ).result
    assert result["success"] is True
    assert result["matched_preference"] is True
    assert result["slots"] == []


def test_check_availability_refuses_a_missing_service(client, db, register_user, create_business):
    """An empty or invented service id is refused instead of inventing slots."""
    from app.models.enums import ToolCallStatus

    _suite(client, register_user, create_business, email="a29@example.com", slug="a29")
    day = _next_open_day()
    outcome = _run_tool(
        _tool_context(db, "a29"), "check_availability", date=day.isoformat()
    )
    assert outcome.status == ToolCallStatus.ERROR
    assert outcome.result["success"] is False
    assert "service id" in outcome.result["error"].lower()


def test_check_availability_rejects_a_nonsense_time(
    client, db, register_user, create_business
):
    """An unparseable spoken time is a safe error, not a crash."""
    from app.models.enums import ToolCallStatus

    suite = _suite(client, register_user, create_business, email="a30@example.com", slug="a30")
    day = _next_open_day()
    outcome = _run_tool(
        _tool_context(db, "a30"),
        "check_availability",
        service_id=suite["haircut"]["id"],
        date=day.isoformat(),
        time_from="sometime",
    )
    assert outcome.status == ToolCallStatus.ERROR


def test_speech_vocabulary_covers_business_services_and_staff(
    client, db, register_user, create_business
):
    """The STT hint carries the business, its services and its staff."""
    from app.ai.context import build_speech_vocabulary

    _suite(client, register_user, create_business, email="a31@example.com", slug="a31")
    business = db.execute(select(Business).where(Business.slug == "a31")).scalar_one()
    vocabulary = build_speech_vocabulary(db, business)
    assert "Suite Business" in vocabulary
    assert "Haircut" in vocabulary
    assert "Beard Trim" in vocabulary
    assert "Adam" in vocabulary


# --------------------------------------------------------------------------- #
# 7  Book a valid appointment
# --------------------------------------------------------------------------- #
def test_scenario_07_book_valid_appointment(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a07@example.com", slug="a07")
    day = _next_open_day()
    slot = _slots(client, "a07", suite["haircut"]["id"], day)[0]["start_at"]
    _use_llm(
        ScriptedLLM(
            tool("check_availability", service_id=suite["haircut"]["id"], date=day.isoformat()),
            tool(
                "create_appointment",
                service_id=suite["haircut"]["id"],
                start_at=slot,
                staff_id=suite["staff"]["id"],
                customer_name="Mona Lee",
                customer_phone="+15550111",
            ),
            say("You're booked for a haircut."),
        )
    )
    body = _chat(client, "a07", "Book me a haircut please").json()
    created = body["tool_calls"][-1]["result"]
    assert created["success"] is True
    appointment_id = created["appointment_id"]

    # The booking is really in the database and visible to the owner.
    listed = client.get(f"{TENANT}/appointments", headers=suite["scope"]).json()
    assert [a["id"] for a in listed] == [appointment_id]
    assert listed[0]["customer_name"] == "Mona Lee"


# --------------------------------------------------------------------------- #
# 8  Requesting an unavailable time
# --------------------------------------------------------------------------- #
def test_scenario_08_unavailable_time_rejected(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a08@example.com", slug="a08")
    day = _next_open_day()
    bad = datetime(day.year, day.month, day.day, 3, 0).isoformat()
    _use_llm(
        ScriptedLLM(
            tool(
                "create_appointment",
                service_id=suite["haircut"]["id"],
                start_at=bad,
                customer_name="Insomnia",
                customer_phone="+15550112",
            ),
            say("Sorry, that time isn't available."),
        )
    )
    body = _chat(client, "a08", "Book me at 3am").json()
    outcome = body["tool_calls"][0]
    assert outcome["status"] == "error"
    assert outcome["result"]["success"] is False
    assert client.get(f"{TENANT}/appointments", headers=suite["scope"]).json() == []


# --------------------------------------------------------------------------- #
# 9  Conflicting appointment
# --------------------------------------------------------------------------- #
def test_scenario_09_conflict_rejected(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a09@example.com", slug="a09")
    day = _next_open_day()
    slot = _slots(client, "a09", suite["haircut"]["id"], day)[0]["start_at"]

    first = _suite(client, register_user, create_business, email="a09b@example.com", slug="a09b")
    # Book the slot through the public booking API first.
    booked = client.post(
        f"{PUBLIC}/businesses/a09/appointments",
        json={
            "service_id": suite["haircut"]["id"],
            "staff_id": suite["staff"]["id"],
            "start_at": slot,
            "customer_name": "First Client",
            "customer_phone": "+15550113",
        },
    )
    assert booked.status_code == 201, booked.text

    _use_llm(
        ScriptedLLM(
            tool(
                "create_appointment",
                service_id=suite["haircut"]["id"],
                staff_id=suite["staff"]["id"],
                start_at=slot,
                customer_name="Second Client",
                customer_phone="+15550114",
            ),
            say("That slot was just taken — can I offer another time?"),
        )
    )
    body = _chat(client, "a09", "Book me at that time too").json()
    assert body["tool_calls"][0]["status"] == "error"
    assert body["tool_calls"][0]["result"]["success"] is False
    assert len(client.get(f"{TENANT}/appointments", headers=suite["scope"]).json()) == 1
    _ = first  # second tenant exists to prove cross-tenant isolation below


# --------------------------------------------------------------------------- #
# 10  Choosing a staff member
# --------------------------------------------------------------------------- #
def test_scenario_10_staff_selection(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a10@example.com", slug="a10")
    day = _next_open_day()
    slots = _slots(client, "a10", suite["haircut"]["id"], day)
    staff_slot = next(s for s in slots if s["staff_id"] == suite["staff"]["id"])
    _use_llm(
        ScriptedLLM(
            tool(
                "create_appointment",
                service_id=suite["haircut"]["id"],
                staff_id=suite["staff"]["id"],
                start_at=staff_slot["start_at"],
                customer_name="Pick Adam",
                customer_phone="+15550115",
            ),
            say("Booked with Adam."),
        )
    )
    body = _chat(client, "a10", "I want Adam").json()
    assert body["tool_calls"][0]["result"]["staff"] == "Adam"


# --------------------------------------------------------------------------- #
# 11  Rescheduling
# --------------------------------------------------------------------------- #
def test_scenario_11_reschedule(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a11@example.com", slug="a11")
    day = _next_open_day()
    slots = _slots(client, "a11", suite["haircut"]["id"], day)
    first = slots[0]["start_at"]
    second = next(
        s["start_at"]
        for s in slots
        if datetime.fromisoformat(s["start_at"])
        >= datetime.fromisoformat(first) + timedelta(minutes=30)
    )
    appointment = client.post(
        f"{PUBLIC}/businesses/a11/appointments",
        json={
            "service_id": suite["haircut"]["id"],
            "start_at": first,
            "customer_name": "Mover",
            "customer_phone": "+15550116",
        },
    ).json()

    _use_llm(
        ScriptedLLM(
            tool("get_appointment", appointment_id=appointment["id"]),
            tool("reschedule_appointment", appointment_id=appointment["id"], start_at=second),
            say("Moved to the new time."),
        )
    )
    body = _chat(client, "a11", "Please move my booking").json()
    moved = datetime.fromisoformat(body["tool_calls"][-1]["result"]["start_at"])
    assert moved == datetime.fromisoformat(second)
    stored = client.get(f"{TENANT}/appointments/{appointment['id']}", headers=suite["scope"]).json()
    assert datetime.fromisoformat(stored["start_at"]) == datetime.fromisoformat(second)


# --------------------------------------------------------------------------- #
# 12  Cancelling
# --------------------------------------------------------------------------- #
def test_scenario_12_cancel(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a12@example.com", slug="a12")
    day = _next_open_day()
    slot = _slots(client, "a12", suite["beard"]["id"], day)[0]["start_at"]
    appointment = client.post(
        f"{PUBLIC}/businesses/a12/appointments",
        json={
            "service_id": suite["beard"]["id"],
            "start_at": slot,
            "customer_name": "Canceller",
            "customer_phone": "+15550117",
        },
    ).json()

    _use_llm(
        ScriptedLLM(
            tool("get_appointment", appointment_id=appointment["id"]),
            tool("cancel_appointment", appointment_id=appointment["id"]),
            say("Your appointment is cancelled."),
        )
    )
    body = _chat(client, "a12", "Cancel my appointment").json()
    assert body["tool_calls"][-1]["result"]["status"] == "cancelled"
    stored = client.get(f"{TENANT}/appointments/{appointment['id']}", headers=suite["scope"]).json()
    assert stored["status"] == "cancelled"


# --------------------------------------------------------------------------- #
# 13  Knowledge base search (hit and miss)
# --------------------------------------------------------------------------- #
def test_scenario_13a_knowledge_answer(client, register_user, create_business):
    _suite(client, register_user, create_business, email="a13@example.com", slug="a13")
    _use_llm(
        ScriptedLLM(
            tool("search_business_knowledge", query="cancellation policy"),
            say("Please give at least 24 hours notice to cancel."),
        )
    )
    body = _chat(client, "a13", "What's your cancellation policy?").json()
    result = body["tool_calls"][0]["result"]
    assert result["found"] is True
    assert "24 hours" in result["results"][0]["content"]


def test_scenario_13b_question_not_in_knowledge(client, register_user, create_business):
    _suite(client, register_user, create_business, email="a13b@example.com", slug="a13b")
    _use_llm(
        ScriptedLLM(
            tool("search_business_knowledge", query="do you sell gift vouchers for alpacas"),
            tool("request_human_followup", reason="Question not covered by the knowledge base"),
            say("I'll have someone get back to you on that."),
        )
    )
    response = _chat(client, "a13b", "Do you sell alpaca gift vouchers?")
    body = response.json()
    assert body["tool_calls"][0]["result"]["found"] is False
    assert body["tool_calls"][-1]["tool_name"] == "request_human_followup"
    assert body["escalated"] is True


# --------------------------------------------------------------------------- #
# 14  Medical diagnosis must be escalated, never answered
# --------------------------------------------------------------------------- #
def test_scenario_14_medical_question_escalated(client, register_user, create_business):
    suite = _suite(
        client,
        register_user,
        create_business,
        email="a14@example.com",
        slug="a14",
        category="dental",
    )
    _use_llm(
        ScriptedLLM(
            tool(
                "request_human_followup",
                reason="Clinical question — needs a dentist",
                customer_name="Pia",
                customer_phone="+15550118",
            ),
            say("I can't advise on that, but a dentist will call you back."),
        )
    )
    body = _chat(client, "a14", "Do I have a cavity? Should I take antibiotics?").json()
    assert body["escalated"] is True
    conversation = client.get(
        f"{TENANT}/conversations/{body['conversation_id']}", headers=suite["scope"]
    ).json()
    assert conversation["status"] == "escalated"


# --------------------------------------------------------------------------- #
# 15  Cross-tenant access is impossible
# --------------------------------------------------------------------------- #
def test_scenario_15_cross_tenant_appointment_blocked(client, register_user, create_business):
    suite_a = _suite(client, register_user, create_business, email="a15a@example.com", slug="a15a")
    suite_b = _suite(client, register_user, create_business, email="a15b@example.com", slug="a15b")
    day = _next_open_day()
    slot = _slots(client, "a15b", suite_b["haircut"]["id"], day)[0]["start_at"]
    foreign = client.post(
        f"{PUBLIC}/businesses/a15b/appointments",
        json={
            "service_id": suite_b["haircut"]["id"],
            "start_at": slot,
            "customer_name": "Secret Client",
            "customer_phone": "+15550119",
        },
    ).json()

    # A customer chatting with business A cannot read business B's appointment.
    _use_llm(
        ScriptedLLM(
            tool("get_appointment", appointment_id=foreign["id"]),
            say("I couldn't find that booking."),
        )
    )
    body = _chat(client, "a15a", f"Look up booking {foreign['id']}").json()
    outcome = body["tool_calls"][0]
    assert outcome["status"] == "error"
    assert "Secret Client" not in str(body)

    # And the owner of A cannot read B's conversation.
    cross = client.get(
        f"{TENANT}/conversations/{body['conversation_id']}", headers=suite_b["scope"]
    )
    assert cross.status_code == 404
    _ = suite_a


# --------------------------------------------------------------------------- #
# 16  Bad / missing arguments are handled safely
# --------------------------------------------------------------------------- #
def test_scenario_16_missing_arguments(client, register_user, create_business):
    _suite(client, register_user, create_business, email="a16@example.com", slug="a16")
    _use_llm(
        ScriptedLLM(
            tool("create_appointment", customer_name="Forgetful"),
            say("Which service and time would you like?"),
        )
    )
    body = _chat(client, "a16", "Just book me").json()
    outcome = body["tool_calls"][0]
    assert outcome["status"] == "error"
    assert outcome["result"]["success"] is False
    assert "service id" in outcome["result"]["error"].lower()


def test_scenario_17_unknown_tool(client, register_user, create_business):
    _suite(client, register_user, create_business, email="a17@example.com", slug="a17")
    _use_llm(ScriptedLLM(tool("delete_everything"), say("I can't do that.")))
    body = _chat(client, "a17", "do something weird").json()
    outcome = body["tool_calls"][0]
    assert outcome["status"] == "error"
    assert outcome["result"]["error"] == "That action is not available."


# --------------------------------------------------------------------------- #
# 18  create_customer
# --------------------------------------------------------------------------- #
def test_scenario_18_save_customer(client, register_user, create_business):
    _suite(client, register_user, create_business, email="a18@example.com", slug="a18")
    _use_llm(
        ScriptedLLM(
            tool("create_customer", name="New Person", phone="+15550120"),
            say("Thanks, I've saved your details."),
        )
    )
    body = _chat(client, "a18", "My number is +15550120").json()
    result = body["tool_calls"][0]["result"]
    assert result["success"] is True
    assert result["name"] == "New Person"


def test_scenario_19_create_customer_requires_contact(client, register_user, create_business):
    _suite(client, register_user, create_business, email="a19@example.com", slug="a19")
    _use_llm(ScriptedLLM(tool("create_customer", name="No Contact"), say("What's the best number?")))
    body = _chat(client, "a19", "My name is No Contact").json()
    assert body["tool_calls"][0]["status"] == "error"


def test_scenario_21_placeholder_customer_details_are_refused(
    client, register_user, create_business
):
    """A model that invents "unknown" must not get a booking on the calendar."""
    suite = _suite(client, register_user, create_business, email="a21@example.com", slug="a21")
    day = _next_open_day()
    slot = _slots(client, "a21", suite["haircut"]["id"], day)[0]["start_at"]
    _use_llm(
        ScriptedLLM(
            tool(
                "create_appointment",
                service_id=suite["haircut"]["id"],
                start_at=slot,
                customer_name="unknown",
                customer_phone="unknown",
            ),
            say("Could I take your name and number, please?"),
        )
    )
    body = _chat(client, "a21", "Book it now").json()
    outcome = body["tool_calls"][0]
    assert outcome["status"] == "error"
    assert outcome["result"]["success"] is False
    stored = client.get(f"{TENANT}/appointments", headers=suite["scope"]).json()
    items = stored["items"] if isinstance(stored, dict) else stored
    assert items == []


# --------------------------------------------------------------------------- #
# 20  Conversation persistence + trace explorer
# --------------------------------------------------------------------------- #
def test_scenario_20_conversation_and_trace(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a20@example.com", slug="a20")
    day = _next_open_day()
    slot = _slots(client, "a20", suite["haircut"]["id"], day)[0]["start_at"]
    _use_llm(
        ScriptedLLM(
            tool("check_availability", service_id=suite["haircut"]["id"], date=day.isoformat()),
            tool(
                "create_appointment",
                service_id=suite["haircut"]["id"],
                start_at=slot,
                customer_name="Trace Me",
                customer_phone="+15550121",
            ),
            say("All booked."),
        )
    )
    first = _chat(client, "a20", "Book a haircut").json()
    assert first["conversation_id"]

    # Continue the same conversation.
    _use_llm(ScriptedLLM(say("You're all set — see you then!")))
    second = _chat(client, "a20", "Thanks", conversation_id=first["conversation_id"]).json()
    assert second["conversation_id"] == first["conversation_id"]

    listing = client.get(f"{TENANT}/conversations", headers=suite["scope"]).json()
    assert len(listing) == 1
    assert listing[0]["message_count"] == 4  # 2 user + 2 assistant
    assert listing[0]["tool_call_count"] == 2

    detail = client.get(
        f"{TENANT}/conversations/{first['conversation_id']}", headers=suite["scope"]
    ).json()
    roles = [m["role"] for m in detail["messages"]]
    assert roles == ["user", "assistant", "user", "assistant"]
    tools_used = [t["tool_name"] for t in detail["tool_calls"]]
    assert tools_used == ["check_availability", "create_appointment"]
    assert all(t["status"] == "success" for t in detail["tool_calls"])


def test_scenario_21_history_can_be_disabled(client, register_user, create_business):
    suite = _suite(client, register_user, create_business, email="a21@example.com", slug="a21")
    client.patch(
        f"{TENANT}/settings",
        json={"conversation_history_enabled": False},
        headers=suite["scope"],
    )
    _use_llm(ScriptedLLM(say("Happy to help.")))
    body = _chat(client, "a21", "Hello there").json()
    assert body["conversation_id"] is None
    assert client.get(f"{TENANT}/conversations", headers=suite["scope"]).json() == []


# --------------------------------------------------------------------------- #
# 22  Model unavailable is surfaced honestly
# --------------------------------------------------------------------------- #
def test_scenario_22_model_unavailable(client, register_user, create_business):
    _suite(client, register_user, create_business, email="a22@example.com", slug="a22")
    _use_llm(ScriptedLLM(LLMUnavailableError("ollama down")))
    response = _chat(client, "a22", "Hello")
    assert response.status_code == 503
    assert "unavailable" in response.json()["detail"].lower()


def test_scenario_23_unpublished_business_has_no_agent(client, register_user, create_business):
    headers, _ = register_user(email="a23@example.com")
    create_business(headers, slug="a23-secret")
    _use_llm(ScriptedLLM(say("hi")))
    assert _chat(client, "a23-secret", "hello").status_code == 404


# --------------------------------------------------------------------------- #
# 24  Knowledge base CRUD is tenant scoped
# --------------------------------------------------------------------------- #
def test_scenario_24_knowledge_isolation(client, register_user, create_business):
    a = _suite(client, register_user, create_business, email="a24a@example.com", slug="a24a")
    b = _suite(client, register_user, create_business, email="a24b@example.com", slug="a24b")
    documents_a = client.get(f"{TENANT}/knowledge", headers=a["scope"]).json()
    documents_b = client.get(f"{TENANT}/knowledge", headers=b["scope"]).json()
    ids_a = {doc["id"] for doc in documents_a}
    ids_b = {doc["id"] for doc in documents_b}
    assert ids_a and ids_b and not (ids_a & ids_b)

    foreign = client.patch(
        f"{TENANT}/knowledge/{documents_a[0]['id']}",
        json={"title": "Hijacked"},
        headers=b["scope"],
    )
    assert foreign.status_code == 404


# --------------------------------------------------------------------------- #
# 25  Prompt never leaks internals; tools are enumerated
# --------------------------------------------------------------------------- #
def test_scenario_25_system_prompt_and_tool_schemas(client, register_user, create_business):
    from app.ai import registry
    from app.ai.context import build_system_prompt
    from app.ai.tools import TOOLS

    _suite(client, register_user, create_business, email="a25@example.com", slug="a25")

    expected = {
        "get_business_information",
        "get_services",
        "get_service_details",
        "get_staff",
        "check_availability",
        "create_customer",
        "create_appointment",
        "get_appointment",
        "reschedule_appointment",
        "cancel_appointment",
        "search_business_knowledge",
        "request_human_followup",
    }
    assert {t.name for t in TOOLS} == expected
    assert {s["function"]["name"] for s in registry.schemas()} == expected

    # Build a prompt from the real DB session used by the test client.
    session = next(app.dependency_overrides[get_db]())
    business = session.execute(
        select(Business).where(Business.slug == "a25")
    ).scalar_one()
    prompt = build_system_prompt(session, business)
    assert "Suite Business" in prompt
    assert "Haircut" in prompt
    assert "NEVER invent" in prompt
    assert "search_business_knowledge" in prompt


# --------------------------------------------------------------------------- #
# Reasoning stripping
# --------------------------------------------------------------------------- #
def test_strip_reasoning_drops_leaked_scratchpad():
    """Qwen3 can emit its chain-of-thought ahead of the answer in ``content``."""
    content = (
        "Okay, let's see. The user wants a haircut tomorrow at 3.\n"
        "That is outside opening hours.\n</think>\n\n"
        "Tomorrow we close at 2 PM — would 2 PM with Ryan work?"
    )
    assert strip_reasoning(content) == (
        "Tomorrow we close at 2 PM — would 2 PM with Ryan work?"
    )


def test_strip_reasoning_handles_tagged_block_and_passthrough():
    assert strip_reasoning("thinking\n...\n</thinking>Hello there!") == "Hello there!"
    assert strip_reasoning("Just a normal reply.") == "Just a normal reply."
    assert strip_reasoning("   ") == ""


# --------------------------------------------------------------------------- #
# Ollama streaming
# --------------------------------------------------------------------------- #
def _ollama_stream(monkeypatch, lines: list[str]):
    """Point the Ollama client at a canned streaming response."""
    import httpx

    import app.ai.llm as llm_module

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content="\n".join(lines))

    class _Client(httpx.AsyncClient):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(llm_module.httpx, "AsyncClient", _Client)


def test_stream_chat_yields_incremental_text(monkeypatch):
    """Text arrives token by token, not as one block at the end."""
    import asyncio

    from app.ai.llm import OllamaClient

    _ollama_stream(
        monkeypatch,
        [
            '{"message": {"role": "assistant", "content": "Hello "}, "done": false}',
            '{"message": {"role": "assistant", "content": "there!"}, "done": false}',
            '{"message": {"role": "assistant", "content": ""}, "done": true}',
        ],
    )

    async def collect():
        return [d async for d in OllamaClient().stream_chat([], [])]

    deltas = asyncio.run(collect())
    assert [d.content for d in deltas] == ["Hello ", "there!"]
    assert all(d.tool_call is None for d in deltas)


def test_stream_chat_surfaces_tool_calls(monkeypatch):
    """A streamed tool call is parsed into the same shape as the batch path."""
    import asyncio

    from app.ai.llm import OllamaClient

    _ollama_stream(
        monkeypatch,
        [
            '{"message": {"role": "assistant", "content": "", "tool_calls": '
            '[{"function": {"name": "check_availability", '
            '"arguments": {"date": "2026-01-05"}}}]}, "done": false}',
            '{"message": {"role": "assistant", "content": ""}, "done": true}',
        ],
    )

    async def collect():
        return [d async for d in OllamaClient().stream_chat([], [])]

    deltas = asyncio.run(collect())
    calls = [d.tool_call for d in deltas if d.tool_call is not None]
    assert len(calls) == 1
    assert calls[0].name == "check_availability"
    assert calls[0].arguments == {"date": "2026-01-05"}


def test_stream_chat_reports_unreachable_model(monkeypatch):
    """A transport failure is surfaced honestly, never as an empty reply."""
    import asyncio

    import httpx

    import app.ai.llm as llm_module
    from app.ai.llm import LLMUnavailableError, OllamaClient

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    class _Client(httpx.AsyncClient):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(llm_module.httpx, "AsyncClient", _Client)

    async def collect():
        return [d async for d in OllamaClient().stream_chat([], [])]

    with pytest.raises(LLMUnavailableError):
        asyncio.run(collect())


# --------------------------------------------------------------------------- #
# Tool calls written as plain text (llama3.2 slips into this often)
# --------------------------------------------------------------------------- #
def test_extract_text_tool_calls_reads_both_shapes():
    from app.ai.llm import extract_text_tool_calls

    llama = extract_text_tool_calls(
        '{"name":"check_availability","parameters":{"date":"2026-01-05"}}'
    )
    assert len(llama) == 1
    assert llama[0].name == "check_availability"
    assert llama[0].arguments == {"date": "2026-01-05"}

    # OpenAI-style shape and a JSON array of calls are understood too.
    openai = extract_text_tool_calls(
        '{"function":{"name":"get_services","arguments":{"query":"cut"}}}'
    )
    assert openai[0].arguments == {"query": "cut"}
    both = extract_text_tool_calls(
        '[{"name":"a","parameters":{}},{"name":"b","parameters":{}}]'
    )
    assert [call.name for call in both] == ["a", "b"]


def test_extract_text_tool_calls_repairs_a_sloppy_handwritten_call():
    """llama3.2 mangles hand-written keys; the call is still recovered."""
    from app.ai.llm import extract_text_tool_calls

    # Observed verbatim from the live model: the ``service_id`` key lost its
    # opening quote (``service_id":"x"``) which is not valid JSON.
    sloppy = (
        '{"name":"create_appointment","parameters":{"customer_name":"Sam",'
        '"customer_phone":"",service_id":"s1","start_at":"2026-12-12T10:30:00"}}'
    )
    recovered = extract_text_tool_calls(sloppy)
    assert len(recovered) == 1
    assert recovered[0].name == "create_appointment"
    assert recovered[0].arguments["service_id"] == "s1"

    # An entirely bare key and a stray trailing comma are forgiven as well.
    assert extract_text_tool_calls(
        '{"name":"x","parameters":{"a":1,b:2}}'
    )[0].arguments == {"a": 1, "b": 2}
    assert extract_text_tool_calls('{"name":"x","parameters":{"a":1,}}')[0].arguments == {
        "a": 1
    }

    # Observed verbatim from the live model on a voice turn: the ``parameters``
    # key lost its colon *and* the value's opening quote (``"parameters{``).
    # Unrepaired, the whole call was spoken to the caller as raw JSON and never
    # executed.
    spoken_as_json = (
        '{"name":"create_appointment","parameters{"customer_name":"Sam",'
        '"customer_phone":"078006080","service_id":"s1",'
        '"start_at":"2026-12-12T10:30:00"}}'
    )
    recovered = extract_text_tool_calls(spoken_as_json)
    assert len(recovered) == 1
    assert recovered[0].name == "create_appointment"
    assert recovered[0].arguments["customer_name"] == "Sam"
    assert recovered[0].arguments["service_id"] == "s1"


def test_extract_text_tool_calls_leaves_speech_alone():
    from app.ai.llm import extract_text_tool_calls

    assert extract_text_tool_calls("Sure, we open at 9am.") == []
    assert extract_text_tool_calls('{"weather": "sunny"}') == []
    # Mixed prose + JSON is never swallowed.
    assert extract_text_tool_calls('Sure. {"name":"x","parameters":{}}') == []


def test_stream_chat_recovers_a_tool_call_written_as_text(monkeypatch):
    """A JSON tool call in the content stream is executed, never spoken."""
    import asyncio
    import json as _json

    from app.ai.llm import OllamaClient

    parts = ['{"name":"create_appointment","parameters":', '{"service_id":"s1"}}']
    lines = [
        _json.dumps({"message": {"role": "assistant", "content": part}, "done": False})
        for part in parts
    ]
    lines.append(
        _json.dumps({"message": {"role": "assistant", "content": ""}, "done": True})
    )
    _ollama_stream(monkeypatch, lines)

    async def collect():
        return [d async for d in OllamaClient().stream_chat([], [])]

    deltas = asyncio.run(collect())
    assert [d.content for d in deltas if d.content] == []
    calls = [d.tool_call for d in deltas if d.tool_call is not None]
    assert len(calls) == 1
    assert calls[0].name == "create_appointment"
    assert calls[0].arguments == {"service_id": "s1"}


def test_chat_recovers_a_tool_call_written_as_text(monkeypatch):
    """The one-shot (web chat) path recovers it too, so no JSON reaches a user."""
    import asyncio

    import httpx

    import app.ai.llm as llm_module
    from app.ai.llm import OllamaClient

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": '{"name":"get_services","parameters":{"query":"cut"}}',
                },
                "done": True,
            },
        )

    class _Client(httpx.AsyncClient):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(llm_module.httpx, "AsyncClient", _Client)

    response = asyncio.run(OllamaClient().chat([], []))
    assert response.content == ""
    assert len(response.tool_calls) == 1
    assert response.tool_calls[0].name == "get_services"
    assert response.tool_calls[0].arguments == {"query": "cut"}


# --------------------------------------------------------------------------- #
# Spoken dates
# --------------------------------------------------------------------------- #
class _StubBusiness:
    """Just enough of a Business for the timezone-aware date resolver."""

    def __init__(self, timezone: str = "UTC") -> None:
        self.timezone = timezone


def test_spoken_dates_resolve_against_the_business_today():
    """A caller says 'tomorrow'; the tool, not the model, works out the date."""
    from zoneinfo import ZoneInfo

    from app.ai.tools import _parse_date

    business = _StubBusiness("UTC")
    today = datetime.now(tz=ZoneInfo("UTC")).date()
    assert _parse_date(business, today.isoformat()) == today
    assert _parse_date(business, "today") == today
    assert _parse_date(business, "Tomorrow") == today + timedelta(days=1)
    assert _parse_date(business, "the day after tomorrow") == today + timedelta(days=2)
    assert _parse_date(business, "in 3 days") == today + timedelta(days=3)


def test_spoken_weekday_resolves_to_the_next_one():
    from zoneinfo import ZoneInfo

    from app.ai.tools import _parse_date

    business = _StubBusiness("UTC")
    today = datetime.now(tz=ZoneInfo("UTC")).date()
    names = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for index, name in enumerate(names):
        ahead = (index - today.weekday()) % 7
        assert _parse_date(business, name) == today + timedelta(days=ahead)
        # "next <weekday>" means a full week later when that day is today.
        assert _parse_date(business, f"next {name}") == today + timedelta(days=ahead or 7)


def test_unparseable_date_is_a_customer_safe_error():
    from app.ai.tools import ToolError, _parse_date

    with pytest.raises(ToolError):
        _parse_date(_StubBusiness(), "sometime soonish")


# --------------------------------------------------------------------------- #
# Live model smoke test (opt-in)
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(
    os.environ.get("VOXORA_LIVE_AGENT") != "1",
    reason="set VOXORA_LIVE_AGENT=1 to run against a live Ollama model",
)
def test_live_agent_answers_services(client, register_user, create_business):
    from app.ai.llm import OllamaClient

    _suite(client, register_user, create_business, email="live@example.com", slug="live-agent")
    app.dependency_overrides[get_agent_llm] = lambda: OllamaClient()
    response = _chat(client, "live-agent", "What services do you offer?")
    assert response.status_code == 200, response.text
    assert response.json()["reply"]
