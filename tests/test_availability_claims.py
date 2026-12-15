"""Three problems from one live chat about a taken VYBOX slot.

Bruce booked the VYBOX Large Booth for Saturday 19:00. Someone else then
asked for the same slot:

1. check_availability said the booth "is already booked at that time
   (booking #11 for Bruce)". The agent got another customer's name.
2. The alternatives it offered were 11:00, 12:00 and 13:00: the first free
   slots of the day, not the ones near 19:00.
3. The agent said the slot "is already booked", which the tool had just
   reported. The claim guard did not count that result, and rewrote the
   sentence into "is not confirmed as booked", next to "that time is no
   longer available".
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from agents.common import claim_guard
from agents.common.claim_verifier import SLOT_TAKEN, find_claims, unverified
from mcp_server import server

BOOTH = "VYBOX Large Booth"


def _next_thursday():
    """Thursday at least two days away: open until 21:00, so 19:00 to 20:00 fits."""
    from datetime import timedelta

    today = server._venue_now().date()
    days = (3 - today.weekday()) % 7
    return today + timedelta(days=days if days >= 2 else days + 7)


@pytest.fixture
def taken_slot(venue_db) -> str:
    """Bruce's 60-minute booking at 19:00 next Thursday; returns that time."""
    start = f"{_next_thursday().isoformat()}T19:00:00"
    booking = server.create_booking("Bruce", "@bruce", BOOTH, start, 6, duration_minutes=60)
    assert "error" not in booking, booking
    return start


# --- 1. no other customer's details ---------------------------------------------------


def test_a_taken_slot_does_not_name_who_booked_it(taken_slot) -> None:
    result = server.check_availability(BOOTH, taken_slot, duration_minutes=60)

    assert result["available"] is False
    assert "already booked" in result["reason"]
    text = json.dumps(result)
    assert "Bruce" not in text and "#" not in text


# --- 2. alternatives near the requested time ------------------------------------------


def test_alternatives_are_the_free_slots_nearest_the_requested_time(taken_slot) -> None:
    result = server.check_availability(BOOTH, taken_slot, duration_minutes=60)

    assert result["alternative_times_same_day"] == ["17:00", "18:00", "20:00"]


# --- 3. the guard reads what check_availability returned ------------------------------


def _mcp(payload: dict) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": False}


def _turn(availability: dict, reply: str) -> SimpleNamespace:
    def part(**kw):
        return SimpleNamespace(**{"function_call": None, "function_response": None, "text": None, **kw})

    args = {"attraction_name": BOOTH, "start_datetime": "2026-12-19T19:00:00", "duration_minutes": 60}
    events = [
        SimpleNamespace(author="sales_agent", invocation_id="inv-1", content=SimpleNamespace(parts=[
            part(function_call=SimpleNamespace(id="c1", name="check_availability", args=args))])),
        SimpleNamespace(author="sales_agent", invocation_id="inv-1", content=SimpleNamespace(parts=[
            part(function_response=SimpleNamespace(id="c1", name="check_availability", response=_mcp(availability)))])),
        SimpleNamespace(author="sales_agent", invocation_id="inv-1", content=SimpleNamespace(parts=[part(text=reply)])),
    ]
    return SimpleNamespace(session=SimpleNamespace(events=events), invocation_id="inv-1", agent_name="sales_agent", state={})


TAKEN = {"available": False, "reason": "VYBOX Large Booth is already booked at that time."}
FREE = {"available": True, "reason": "Time slot is available."}


@pytest.mark.parametrize("reply", [
    "Sorry, the 7:00 PM slot is already booked. Would 6:00 PM or 8:00 PM work?",
    "Unfortunately that slot's already booked. How about 8:00 PM?",
])
def test_repeating_that_the_slot_is_taken_is_left_alone(reply: str) -> None:
    assert claim_guard.make_claim_guard()(_turn(TAKEN, reply)) is None


def test_saying_you_are_booked_after_a_free_slot_check_is_still_corrected() -> None:
    corrected = claim_guard.make_claim_guard()(_turn(FREE, "Great news, your session is booked for 7:00 PM!"))

    assert corrected is not None
    assert "is booked for" not in corrected.parts[0].text


def test_slot_taken_evidence_does_not_back_i_booked() -> None:
    claims = find_claims("I've booked the 7:00 PM slot for you.", [(SLOT_TAKEN, {})])

    assert unverified(claims)
