"""create_booking runs only after the customer has had a turn to say yes.

The eval found that gemini-3.5-flash-lite booked in the same turn the
customer asked, every time. The rule was only in the prompt, so a model
change broke it. The gate below enforces it in code: create_booking is
refused unless the same slot was checked with check_availability in an
EARLIER turn (an earlier invocation), so the customer has seen the details
and answered since.
"""

from types import SimpleNamespace

from agents.common import booking_gate
from agents.common.claim_verifier import response_failed

SLOT = {"attraction_name": "360 Flight", "start_datetime": "2026-12-19T15:00:00"}
BOOKING = {**SLOT, "customer_name": "Mia Tran", "contact": "@miatran", "party_size": 2}


def _event(invocation_id: str, name: str, args: dict) -> SimpleNamespace:
    call = SimpleNamespace(id="c", name=name, args=args)
    part = SimpleNamespace(function_call=call, function_response=None, text=None)
    return SimpleNamespace(invocation_id=invocation_id, content=SimpleNamespace(parts=[part]))


def _gate(events: list, args: dict = BOOKING, tool_name: str = "create_booking", invocation_id: str = "turn-2"):
    context = SimpleNamespace(session=SimpleNamespace(events=events), invocation_id=invocation_id)
    return booking_gate.booking_confirmation_gate(SimpleNamespace(name=tool_name), args, context)


def test_booking_with_no_availability_check_is_refused() -> None:
    result = _gate([])

    assert result is not None
    assert response_failed(result)
    assert result["booked"] is False


def test_booking_in_the_same_turn_as_the_check_is_refused() -> None:
    events = [_event("turn-2", "check_availability", SLOT)]

    result = _gate(events)

    assert result is not None and response_failed(result)
    assert "confirm" in result["error"].lower()


def test_booking_after_a_check_in_an_earlier_turn_is_allowed() -> None:
    events = [_event("turn-1", "check_availability", SLOT)]

    assert _gate(events) is None


def test_a_check_for_a_different_time_does_not_count() -> None:
    events = [_event("turn-1", "check_availability", {**SLOT, "start_datetime": "2026-12-19T16:00:00"})]

    assert _gate(events) is not None


def test_a_check_for_a_different_attraction_does_not_count() -> None:
    events = [_event("turn-1", "check_availability", {**SLOT, "attraction_name": "Car Racing"})]

    assert _gate(events) is not None


def test_slot_matching_ignores_case_seconds_and_partial_names() -> None:
    events = [_event("turn-1", "check_availability", {"attraction_name": "360 flight", "start_datetime": "2026-12-19T15:00"})]

    assert _gate(events, {**BOOKING, "attraction_name": "360 Flight", "start_datetime": "2026-12-19T15:00:00"}) is None


def test_other_tools_pass_through() -> None:
    assert _gate([], args={}, tool_name="get_pricing") is None


def test_the_sales_agent_uses_the_gate() -> None:
    from agents.sales_agent.agent import create_sales_agent

    assert create_sales_agent().before_tool_callback is booking_gate.booking_confirmation_gate
