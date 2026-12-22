"""A slot that has already started cannot be booked.

check_availability and create_booking checked opening hours and overlaps
but not the clock: on 22 Dec 2026, "360 Flight on 2 Dec at 15:00" came back
available and was saved as a pending booking. schedule_post already refused
a past time.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from mcp_server import server

RIDE = "360 Flight"  # 15-minute ride, open 9:00 to 21:00 on a Thursday
NOW = datetime(2027, 1, 14, 15, 5)  # a Thursday


@pytest.fixture
def at_five_past_three(venue_db, monkeypatch):
    monkeypatch.setattr(server, "_venue_now", lambda: NOW)
    conn = sqlite3.connect(venue_db)
    conn.execute("DELETE FROM bookings")
    conn.commit()
    conn.close()
    return venue_db


@pytest.mark.parametrize("start", ["2027-01-07T15:00:00", "2027-01-14T10:00:00", "2027-01-14T15:00:00"])
def test_a_past_slot_is_not_available(at_five_past_three, start: str) -> None:
    result = server.check_availability(RIDE, start)

    assert result["available"] is False
    assert "already passed" in result["reason"]
    assert "Thursday 14 January 2027, 3:05 PM" in result["reason"]  # so the agent can correct itself


def test_a_past_slot_is_not_booked(at_five_past_three) -> None:
    result = server.create_booking("Kim Le", "@kimle", RIDE, "2027-01-07T15:00:00", 2)

    assert "already passed" in result["error"]
    conn = sqlite3.connect(at_five_past_three)
    assert conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 0
    conn.close()


def test_a_later_slot_today_can_still_be_booked(at_five_past_three) -> None:
    assert server.check_availability(RIDE, "2027-01-14T15:15:00")["available"] is True
    assert server.create_booking("Kim Le", "@kimle", RIDE, "2027-01-14T15:15:00", 2)["status"] == "pending"


def test_suggested_times_are_not_in_the_past(at_five_past_three) -> None:
    server.create_booking("Kim Le", "@kimle", RIDE, "2027-01-14T15:15:00", 2)

    result = server.check_availability(RIDE, "2027-01-14T15:15:00")

    assert result["alternative_times_same_day"] == ["15:30", "15:45", "16:00"]
