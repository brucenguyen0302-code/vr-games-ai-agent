"""The venue's opening hours: the one place they are written down.

The owner: open every day, from 9:00 until Bankstown Central closes.
Centre hours from bankstowncentral.com.au/opening-hours, read 15 Dec 2026:
Mon-Wed 9:00-17:30, Thu 9:00-21:00, Fri 9:00-17:30, Sat-Sun 9:00-17:00.
The site showed no special holiday hours; update OPENING_HOURS if the
centre changes its hours.

The booking rules (mcp_server/server.py) and the opening_hours policy that
get_venue_policies returns both read this module, so they cannot disagree.
"""

from __future__ import annotations

from datetime import date, datetime, time

# weekday() -> (opens, closes), Sydney local time
OPENING_HOURS: dict[int, tuple[time, time]] = {
    0: (time(9, 0), time(17, 30)),  # Monday
    1: (time(9, 0), time(17, 30)),  # Tuesday
    2: (time(9, 0), time(17, 30)),  # Wednesday
    3: (time(9, 0), time(21, 0)),   # Thursday (late night)
    4: (time(9, 0), time(17, 30)),  # Friday
    5: (time(9, 0), time(17, 0)),   # Saturday
    6: (time(9, 0), time(17, 0)),   # Sunday
}


def hours_on(day: date) -> tuple[datetime, datetime] | None:
    """Opening and closing time on `day`, or None if closed that day."""
    hours = OPENING_HOURS.get(day.weekday())
    if hours is None:
        return None
    opens, closes = hours
    return datetime.combine(day, opens), datetime.combine(day, closes)


def _hhmm(t: time) -> str:
    return f"{t.hour}:{t.minute:02d}"


def describe() -> str:
    """The hours in one sentence, for the opening_hours policy."""
    h = {day: f"{_hhmm(o)} to {_hhmm(c)}" for day, (o, c) in OPENING_HOURS.items()}
    return (
        "Open every day (Sydney time): Monday to Wednesday "
        f"{h[0]}, Thursday {h[3]}, Friday {h[4]}, Saturday and Sunday {h[5]}. "
        "Hours follow Bankstown Central shopping centre."
    )
