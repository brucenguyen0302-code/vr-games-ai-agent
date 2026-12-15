"""The sales agent talks to customers, so it must not see other customers.

get_upcoming_bookings returned every booking with the customer's name and
contact. In a live chat a second customer was told the slot was "taken by
the booking I just made for Bruce". The tool now lists bookings without
names or contacts. With `contact`, it returns that customer's own bookings
in full, so "what's my booking?" still works.
"""

from __future__ import annotations

import json

import pytest

from mcp_server import server

BOOTH = "VYBOX Large Booth"


def _next_thursday():
    """Thursday at least two days away: open until 21:00, so 19:00 to 20:00 fits."""
    from datetime import timedelta

    today = server._venue_now().date()
    days = (3 - today.weekday()) % 7
    return today + timedelta(days=days if days >= 2 else days + 7)


@pytest.fixture
def bruce_booking(venue_db) -> dict:
    start = f"{_next_thursday().isoformat()}T19:00:00"
    booking = server.create_booking("Bruce", "@Bruce_Test", BOOTH, start, 6, duration_minutes=60)
    assert "error" not in booking, booking
    return booking


def test_the_listing_has_no_names_or_contacts(bruce_booking) -> None:
    rows = server.get_upcoming_bookings(days_ahead=14)

    assert any(r["id"] == bruce_booking["id"] for r in rows)
    assert all("customer_name" not in r and "contact" not in r for r in rows)
    assert "Bruce" not in json.dumps(rows)


def test_the_listing_still_shows_what_is_taken(bruce_booking) -> None:
    row = next(r for r in server.get_upcoming_bookings(days_ahead=14) if r["id"] == bruce_booking["id"])

    assert row["attraction_name"] == BOOTH
    assert row["start_datetime"].endswith("T19:00:00")
    assert row["party_size"] == 6


@pytest.mark.parametrize("contact", ["@Bruce_Test", "bruce_test", " @BRUCE_TEST "])
def test_a_customer_sees_their_own_booking_in_full(bruce_booking, contact: str) -> None:
    rows = server.get_upcoming_bookings(days_ahead=14, contact=contact)

    assert [r["id"] for r in rows] == [bruce_booking["id"]]
    assert rows[0]["customer_name"] == "Bruce"


def test_another_contact_does_not_get_bruces_booking(bruce_booking) -> None:
    assert server.get_upcoming_bookings(days_ahead=14, contact="@someone_else") == []


def test_the_sales_prompt_forbids_naming_other_customers() -> None:
    from agents.sales_agent.agent import INSTRUCTION

    assert "never tell a customer who" in INSTRUCTION.lower()
