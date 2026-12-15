"""The owner confirms bookings; the agent never says a booking is confirmed.

create_booking has always stored new bookings as 'pending', but nothing in
the project could turn 'pending' into 'confirmed', so every booking stayed
pending, while the agent told the customer "All set!". Now:

- owner functions (not agent tools) list pending bookings and confirm or
  cancel one; the Owner tab has buttons for them,
- create_booking's result tells the agent the booking is held until the
  venue confirms it.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from mcp_server import owner_bookings, server

RIDE = "360 Flight"


def _next_monday_at(hhmm: str) -> str:
    today = server._venue_now().date()
    days = (0 - today.weekday()) % 7
    day = today + timedelta(days=days if days >= 2 else days + 7)
    return f"{day.isoformat()}T{hhmm}:00"


@pytest.fixture
def booking(venue_db) -> dict:
    result = server.create_booking("Kim Le", "@kimle", RIDE, _next_monday_at("10:00"), 2)
    assert "error" not in result, result
    return result


# --- what the agent is told ---------------------------------------------------------


def test_a_new_booking_is_pending_and_the_agent_is_told_why(booking) -> None:
    assert booking["status"] == "pending"
    note = booking["note"].lower()
    assert "venue" in note and "confirm" in note
    assert "do not say it is confirmed" in note


# --- the owner's side ---------------------------------------------------------------


def test_the_owner_sees_pending_bookings_with_customer_details(booking) -> None:
    rows = owner_bookings.list_pending()

    row = next(r for r in rows if r["id"] == booking["id"])
    assert row["customer_name"] == "Kim Le"
    assert row["contact"] == "@kimle"
    assert row["attraction_name"] == RIDE


def test_confirming_a_booking(booking, db_value) -> None:
    result = owner_bookings.confirm(booking["id"])

    assert result["status"] == "confirmed"
    assert db_value("SELECT status FROM bookings WHERE id = ?", (booking["id"],)) == "confirmed"
    assert all(r["id"] != booking["id"] for r in owner_bookings.list_pending())


def test_a_booking_is_confirmed_only_once(booking) -> None:
    owner_bookings.confirm(booking["id"])

    assert "error" in owner_bookings.confirm(booking["id"])


def test_cancelling_frees_the_slot(booking, db_value) -> None:
    assert server.check_availability(RIDE, booking["start_datetime"])["available"] is False

    result = owner_bookings.cancel(booking["id"])

    assert result["status"] == "cancelled"
    assert db_value("SELECT status FROM bookings WHERE id = ?", (booking["id"],)) == "cancelled"
    assert server.check_availability(RIDE, booking["start_datetime"])["available"] is True


def test_a_confirmed_booking_can_still_be_cancelled(booking) -> None:
    owner_bookings.confirm(booking["id"])

    assert owner_bookings.cancel(booking["id"])["status"] == "cancelled"
    assert "error" in owner_bookings.cancel(booking["id"])


def test_an_unknown_booking_is_an_error(venue_db) -> None:
    assert "error" in owner_bookings.confirm(99999)
    assert "error" in owner_bookings.cancel(99999)


def test_the_agent_has_no_tool_to_confirm_or_cancel(venue_db) -> None:
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}

    assert not {n for n in names if "confirm" in n or "cancel_booking" in n}


# --- the Owner tab ------------------------------------------------------------------


def test_owner_tab_buttons(booking) -> None:
    import owner_bookings_ui as ui

    assert ui.confirm_action(None).startswith("⚠️")
    assert ui.confirm_action(booking["id"]).startswith("✅")
    assert ui.cancel_action(booking["id"]).startswith("🗑️")
    assert ui.confirm_action(booking["id"]).startswith("⚠️")  # already cancelled


def test_owner_tab_table_lists_pending_bookings(booking) -> None:
    import owner_bookings_ui as ui

    rows = ui.refresh()

    assert any(r[0] == booking["id"] and "Kim Le" in r for r in rows)
