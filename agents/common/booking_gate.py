"""Booking only after the customer has had a turn to say yes.

Runs as an ADK before_tool_callback on the sales agent. create_booking is
refused unless the same slot (attraction and start time) was checked with
check_availability in an EARLIER turn of this session. An earlier turn
means the agent showed the customer the details and the customer has
written back since, which is when "yes, book it" can happen.

Why here and not in the prompt alone: the prompt already said "confirm
before booking", and gemini-3.5-flash-lite still booked in the first turn
every time. A rule in code holds whatever model runs.

Why not in the MCP server: the server sees one tool call at a time and
knows nothing about conversation turns. The ADK session does.

Limit: the gate checks the slot, not the party size. If the customer
changes only the number of people in their reply, the agent can book
without showing the new total again.
"""

from __future__ import annotations

from typing import Any, Iterable

GATED_TOOL = "create_booking"
CHECK_TOOL = "check_availability"

NOT_CONFIRMED = (
    "Not booked: the customer has not confirmed this booking yet. Tell them the attraction, "
    "date and time, party size and total price, and ask them to confirm. Call create_booking "
    "only after they say yes in their next message. Do not say it is booked."
)


def _norm_time(value: Any) -> str:
    """'2026-12-19T15:00:00' and '2026-12-19 15:00' both become '2026-12-19T15:00'."""
    return str(value or "").strip().replace(" ", "T")[:16]


def _norm_name(value: Any) -> str:
    return " ".join(str(value or "").lower().split())


def _same_slot(checked: dict, booking: dict) -> bool:
    if _norm_time(checked.get("start_datetime")) != _norm_time(booking.get("start_datetime")):
        return False
    a, b = _norm_name(checked.get("attraction_name")), _norm_name(booking.get("attraction_name"))
    return bool(a and b) and (a in b or b in a)


def _earlier_checks(events: Iterable[Any], invocation_id: str) -> list[dict]:
    """Args of every check_availability call made in an earlier turn."""
    return [
        dict(part.function_call.args or {})
        for event in events
        if event.invocation_id != invocation_id and event.content
        for part in event.content.parts or []
        if getattr(part, "function_call", None) and part.function_call.name == CHECK_TOOL
    ]


def booking_confirmation_gate(tool: Any, args: dict, tool_context: Any) -> dict | None:
    """Return None to let the tool run, or a refusal the model sees as the result."""
    if tool.name != GATED_TOOL:
        return None
    checks = _earlier_checks(tool_context.session.events, tool_context.invocation_id)
    if any(_same_slot(check, args) for check in checks):
        return None
    return {"error": NOT_CONFIRMED, "booked": False}
