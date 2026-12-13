"""Times the agents send to tools are venue wall-clock times in Sydney.

Seen in docs/transcripts/publishing_pipeline.md: the model meant 19:00 on a
Friday, sent "...T19:00:00Z", and the tool silently stored 05:00 Saturday
while the model told the user "Friday at 19:00". These tests pin down the
contract: local time is stored as given, a wrong offset is refused with a
clear error, and the tool reports back the time it actually stored.
"""

from datetime import datetime
from typing import Callable

from mcp_server import server

# A Friday in January of next year: always in the future, always in
# Sydney daylight saving time (AEDT, UTC+11).
_YEAR = datetime.now().year + 1
_FRIDAY = next(d for d in range(1, 8) if datetime(_YEAR, 1, d).weekday() == 4)
SUMMER_FRIDAY = f"{_YEAR}-01-{_FRIDAY:02d}"
CAPTION = "Race night at Innoviz Crown! @thrillmates"


def _schedule(when: str) -> dict:
    return server.schedule_post(
        platform="instagram", image_path="test.png", caption=CAPTION, scheduled_datetime=when
    )


def _post_count(db_value: Callable) -> int:
    return db_value("SELECT COUNT(*) FROM scheduled_posts")


def test_local_time_is_stored_as_given_and_echoed(venue_db, db_value: Callable) -> None:
    result = _schedule(f"{SUMMER_FRIDAY}T19:00:00")

    assert "error" not in result, result
    assert result["scheduled_datetime"] == f"{SUMMER_FRIDAY}T19:00:00"
    assert result["scheduled_local_display"].startswith("Friday")
    assert "7:00 PM" in result["scheduled_local_display"]


def test_utc_z_time_is_refused_not_silently_shifted(venue_db, db_value: Callable) -> None:
    before = _post_count(db_value)

    result = _schedule(f"{SUMMER_FRIDAY}T19:00:00Z")

    assert "error" in result
    assert "local" in result["error"].lower()
    assert _post_count(db_value) == before


def test_correct_sydney_summer_offset_is_accepted(venue_db) -> None:
    result = _schedule(f"{SUMMER_FRIDAY}T19:00:00+11:00")

    assert "error" not in result, result
    assert result["scheduled_datetime"] == f"{SUMMER_FRIDAY}T19:00:00"


def test_winter_offset_in_summer_is_refused(venue_db) -> None:
    """+10:00 is Sydney's offset in winter only. In January it points at
    a different wall-clock hour, so it must not be accepted as local time."""
    result = _schedule(f"{SUMMER_FRIDAY}T19:00:00+10:00")

    assert "error" in result


def test_create_booking_refuses_utc_z_time(venue_db, db_value: Callable) -> None:
    before = db_value("SELECT COUNT(*) FROM bookings")

    result = server.create_booking(
        customer_name="Test Customer",
        contact="@test_customer",
        attraction_name="car racing",
        start_datetime=f"{SUMMER_FRIDAY}T14:00:00Z",
        party_size=1,
    )

    assert "error" in result
    assert "local" in result["error"].lower()
    assert db_value("SELECT COUNT(*) FROM bookings") == before


def _first_sunday(month: int) -> int:
    return next(d for d in range(1, 8) if datetime(_YEAR, month, d).weekday() == 6)


def test_time_skipped_by_daylight_saving_is_refused() -> None:
    """Clocks jump 02:00 -> 03:00 on the first Sunday of October, so 02:30
    that day never happens in Sydney."""
    gap = f"{_YEAR}-10-{_first_sunday(10):02d}T02:30:00"

    dt, err = server._parse_venue_input(gap)

    assert dt is None
    assert "does not exist" in err


def test_repeated_hour_accepts_both_real_offsets() -> None:
    """Clocks go 03:00 -> 02:00 on the first Sunday of April, so 02:30
    happens twice: first at +11:00, then at +10:00. Both are real."""
    day = f"{_YEAR}-04-{_first_sunday(4):02d}"

    for offset in ("+11:00", "+10:00"):
        dt, err = server._parse_venue_input(f"{day}T02:30:00{offset}")
        assert err is None, (offset, err)
        assert dt.isoformat() == f"{day}T02:30:00"


def test_refusal_message_does_not_suggest_z() -> None:
    _, err = server._parse_venue_input(f"{SUMMER_FRIDAY}T19:00:00Z")

    assert "no offset and no 'Z'" in err


def test_venue_timezone_follows_daylight_saving() -> None:
    summer = datetime(_YEAR, 1, 15, 12, tzinfo=server.VENUE_TZ)
    winter = datetime(_YEAR, 7, 15, 12, tzinfo=server.VENUE_TZ)

    assert summer.utcoffset().total_seconds() == 11 * 3600
    assert winter.utcoffset().total_seconds() == 10 * 3600
