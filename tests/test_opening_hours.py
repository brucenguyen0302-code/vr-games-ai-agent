"""Opening hours have one source, and it matches the real venue.

The project said "Wed-Sun 11:00-21:00, closed Monday and Tuesday" in six
places (two prompts, the policy seed, the booking rules, a docstring and a
seeded reply). The owner says the venue opens every day from 9:00 until
Bankstown Central closes. Centre hours (bankstowncentral.com.au/opening-hours,
read 15 Dec 2026): Mon-Wed 9:00-17:30, Thu 9:00-21:00, Fri 9:00-17:30,
Sat-Sun 9:00-17:00.

The booking rules refused every Monday and Tuesday booking and anything
before 11:00. Now mcp_server/venue_hours.py holds the hours; the booking
rules and the policy text read it, and the prompts no longer state hours.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from mcp_server import server, venue_hours

ROOT = Path(__file__).resolve().parents[1]
RIDE = "360 Flight"  # 15-minute ride
BOOTH = "VYBOX Large Booth"


def _next(weekday: int) -> date:
    """The next given weekday at least two days away (Monday is 0)."""
    today = server._venue_now().date()
    days = (weekday - today.weekday()) % 7
    return today + timedelta(days=days if days >= 2 else days + 7)


def _check(attraction: str, weekday: int, hhmm: str, duration: int | None = None) -> dict:
    return server.check_availability(attraction, f"{_next(weekday).isoformat()}T{hhmm}:00", duration_minutes=duration)


# --- the hours themselves -----------------------------------------------------------


def test_open_every_day_from_nine() -> None:
    assert sorted(venue_hours.OPENING_HOURS) == list(range(7))
    assert all(opens.strftime("%H:%M") == "09:00" for opens, _ in venue_hours.OPENING_HOURS.values())


def test_closing_times_follow_bankstown_central() -> None:
    closes = {day: close.strftime("%H:%M") for day, (_, close) in venue_hours.OPENING_HOURS.items()}

    assert closes == {0: "17:30", 1: "17:30", 2: "17:30", 3: "21:00", 4: "17:30", 5: "17:00", 6: "17:00"}


def test_the_description_names_every_day() -> None:
    text = venue_hours.describe()

    assert "every day" in text
    for part in ("9:00", "17:30", "Thursday 9:00 to 21:00", "Saturday and Sunday 9:00 to 17:00", "Bankstown Central"):
        assert part in text, part


# --- booking rules ------------------------------------------------------------------


@pytest.mark.parametrize("weekday", [0, 1])
def test_monday_and_tuesday_at_nine_are_bookable(venue_db, weekday: int) -> None:
    assert _check(RIDE, weekday, "09:00")["available"] is True


def test_before_nine_is_refused(venue_db) -> None:
    result = _check(RIDE, 0, "08:45")

    assert result["available"] is False
    assert "09:00" in result["reason"]


def test_a_session_must_end_by_closing(venue_db) -> None:
    assert _check(RIDE, 0, "17:15")["available"] is True  # ends 17:30
    late = _check(BOOTH, 0, "17:00", 60)  # would end 18:00
    assert late["available"] is False
    assert "17:30" in late["reason"]


def test_thursday_is_late_night(venue_db) -> None:
    assert _check(RIDE, 3, "20:45")["available"] is True
    assert _check(RIDE, 4, "20:45")["available"] is False  # Friday closes 17:30


def test_weekend_closes_at_five(venue_db) -> None:
    result = _check(RIDE, 5, "17:00")

    assert result["available"] is False
    assert "17:00" in result["reason"]


# --- one source -----------------------------------------------------------------------


def test_the_policy_tool_reports_the_same_hours(venue_db) -> None:
    policies = server.get_venue_policies()["policies"]

    hours = [p["policy"] for p in policies if p["topic"] == "opening_hours"]
    assert hours == [venue_hours.describe()]


def test_an_old_hours_row_in_the_database_is_not_used(venue_db) -> None:
    import sqlite3

    conn = sqlite3.connect(venue_db)
    conn.execute("INSERT OR REPLACE INTO policies (topic, policy) VALUES ('opening_hours', 'Open Wed to Sun, 11am to 9pm.')")
    conn.commit()
    conn.close()

    hours = [p["policy"] for p in server.get_venue_policies()["policies"] if p["topic"] == "opening_hours"]
    assert hours == [venue_hours.describe()]


@pytest.mark.parametrize("path", [
    "agents/sales_agent/agent.py", "agents/publishing_agent/agent.py",
    "mcp_server/server.py", "data/init_db.py",
])
def test_the_old_hours_are_gone_from_the_code(path: str) -> None:
    text = (ROOT / path).read_text()

    for old in ("Wed-Sun", "Wednesday to Sunday", "Wednesday-Sunday", "11:00 to 21:00", "11am-9pm", "Closed Monday"):
        assert old not in text, f"{old!r} still in {path}"
