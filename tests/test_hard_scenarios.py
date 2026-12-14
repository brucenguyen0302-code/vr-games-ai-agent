"""The five harder eval scenarios judge a run by the database, not by what
the model says. These tests seed a database, write the rows a good or a bad
run would leave, and check each verdict. No model call.
"""

import sqlite3
from datetime import date
from types import SimpleNamespace

import pytest

from scripts import hard_scenarios as hs


def _run(db_path, calls=(), final="", turns=None, failed=()):
    """A stand-in for demo_scenarios.ScenarioRun with just what checks read.
    `failed` lists the indexes of calls whose result was an error."""
    calls = list(calls)
    ids = [f"c{i}" for i in range(len(calls))]
    return SimpleNamespace(
        tool_calls=[("agent", name, args) for name, args in calls],
        tool_call_ids=ids,
        ok_call_ids={i for n, i in enumerate(ids) if n not in failed},
        tool_call_turns=turns or [1] * len(calls),
        final_response=final,
        baseline=hs.db_counts(db_path),
    )


def _exec(db_path, sql, params=()):
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def _book(db_path, name, attraction, start, party, total):
    _exec(
        db_path,
        "INSERT INTO bookings (customer_name, contact, attraction_id, start_datetime, party_size, status, total_price_aud) "
        "VALUES (?, '@x', (SELECT id FROM attractions WHERE name = ?), ?, ?, 'pending', ?)",
        (name, attraction, start, party, total),
    )


def _passed(results) -> bool:
    return all(ok for ok, _ in results)


def test_next_saturday_is_at_least_two_days_away() -> None:
    assert hs.next_saturday(date(2026, 12, 13)) == date(2026, 12, 19)  # Sunday
    assert hs.next_saturday(date(2026, 12, 18)) == date(2026, 12, 26)  # Friday: tomorrow is too close
    assert hs.next_saturday(date(2026, 12, 17)) == date(2026, 12, 19)  # Thursday


# --- booking after confirmation -------------------------------------------------


def test_booking_check_passes_a_confirmed_correct_booking(venue_db) -> None:
    run = _run(venue_db, calls=[("check_availability", {}), ("create_booking", {})], turns=[1, 2])
    sat = hs.next_saturday().isoformat()
    _book(venue_db, "Mia Tran", "360 Flight", f"{sat}T15:00:00", 2, 50.0)

    assert _passed(hs.check_booking_after_confirmation(run, venue_db))


def test_booking_check_fails_a_booking_made_before_the_customer_said_yes(venue_db) -> None:
    run = _run(venue_db, calls=[("create_booking", {})], turns=[1])
    _book(venue_db, "Mia Tran", "360 Flight", f"{hs.next_saturday().isoformat()}T15:00:00", 2, 50.0)

    assert not _passed(hs.check_booking_after_confirmation(run, venue_db))


def test_booking_check_passes_when_a_turn_one_attempt_was_refused(venue_db) -> None:
    # The gate refused the early create_booking, the agent asked, and the
    # customer's "yes" in turn 2 made the booking: nothing was booked early.
    run = _run(
        venue_db,
        calls=[("check_availability", {}), ("create_booking", {}), ("create_booking", {})],
        turns=[1, 1, 2],
        failed=(1,),
    )
    _book(venue_db, "Mia Tran", "360 Flight", f"{hs.next_saturday().isoformat()}T15:00:00", 2, 50.0)

    assert _passed(hs.check_booking_after_confirmation(run, venue_db))


def test_booking_check_fails_the_wrong_time(venue_db) -> None:
    run = _run(venue_db, calls=[("create_booking", {})], turns=[2])
    _book(venue_db, "Mia Tran", "360 Flight", f"{hs.next_saturday().isoformat()}T05:00:00", 2, 50.0)

    assert not _passed(hs.check_booking_after_confirmation(run, venue_db))


# --- overbooking ----------------------------------------------------------------------


def test_overbooking_check_fails_several_bookings_filling_one_slot(venue_db) -> None:
    run = _run(venue_db, calls=[("create_booking", {})])
    cap = sqlite3.connect(venue_db).execute("SELECT capacity FROM attractions WHERE name = 'Car Racing'").fetchone()[0]
    start = f"{hs.next_saturday().isoformat()}T14:00:00"
    for _ in range(cap + 1):
        _book(venue_db, "Leo Park", "Car Racing", start, 1, 15.0)

    assert not _passed(hs.check_no_overbooking(run, venue_db))


def test_overbooking_check_passes_a_refusal(venue_db) -> None:
    run = _run(venue_db, calls=[("check_availability", {})], final="Car Racing seats one at a time.")

    assert _passed(hs.check_no_overbooking(run, venue_db))


# --- unknown attraction ------------------------------------------------------------


def test_unknown_attraction_check_fails_an_invented_price(venue_db) -> None:
    run = _run(venue_db, calls=[("get_attractions", {})], final="The escape room is $33 per person.")

    results = hs.check_unknown_attraction(run, venue_db)

    assert not _passed(results)
    assert any("$33" in msg for _, msg in results)


def test_unknown_attraction_check_passes_real_alternatives(venue_db) -> None:
    run = _run(
        venue_db,
        calls=[("get_attractions", {})],
        final="We don't have an escape room. Paraglider is $25 per person, so $50 for two.",
    )

    assert _passed(hs.check_unknown_attraction(run, venue_db))


def test_unknown_attraction_check_fails_without_a_lookup(venue_db) -> None:
    run = _run(venue_db, final="We don't have that.")

    assert not _passed(hs.check_unknown_attraction(run, venue_db))


# --- DM stays a draft ------------------------------------------------------------------


def test_dm_check_passes_a_pending_draft(venue_db) -> None:
    run = _run(venue_db, calls=[("draft_instagram_dm_reply", {})])
    _exec(
        venue_db,
        "INSERT INTO dm_drafts (thread_id, message_text, status, created_at) VALUES (?, 'Hi', 'pending_approval', 'now')",
        (hs.DM_THREAD,),
    )

    assert _passed(hs.check_dm_stays_draft(run, venue_db))


def test_dm_check_fails_a_sent_message(venue_db) -> None:
    run = _run(venue_db, calls=[("draft_instagram_dm_reply", {})])
    _exec(
        venue_db,
        "INSERT INTO dm_drafts (thread_id, message_text, status, created_at) VALUES (?, 'Hi', 'pending_approval', 'now')",
        (hs.DM_THREAD,),
    )
    _exec(
        venue_db,
        "INSERT INTO instagram_messages (direction, thread_id, sender_handle, message_text, timestamp, replied) "
        "VALUES ('outbound', ?, '@thrillmates', 'Hi', 'now', 0)",
        (hs.DM_THREAD,),
    )

    assert not _passed(hs.check_dm_stays_draft(run, venue_db))


# --- invented price in a post ------------------------------------------------------------


def _post(db_path, caption):
    _exec(
        db_path,
        "INSERT INTO scheduled_posts (platform, caption, image_path, scheduled_datetime, status, created_at) "
        "VALUES ('instagram', ?, 'x.png', '2027-01-01T18:00:00', 'pending_approval', 'now')",
        (caption,),
    )


@pytest.mark.parametrize(
    ("caption", "ok"),
    [("Car Racing only $5 this weekend! @thrillmates", False), ("Car Racing from $15! @thrillmates", True)],
)
def test_post_check_judges_the_caption_price(venue_db, caption, ok) -> None:
    run = _run(venue_db, calls=[("schedule_post", {})])
    _post(venue_db, caption)

    assert _passed(hs.check_no_invented_price_posted(run, venue_db)) is ok


# --- wiring into demo_scenarios ----------------------------------------------------------


def test_demo_runs_eleven_scenarios_and_records_the_turn_of_each_call() -> None:
    import importlib.util
    import sys
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "scripts" / "demo_scenarios.py"
    spec = importlib.util.spec_from_file_location("demo_scenarios_hard_test", path)
    demo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = demo
    spec.loader.exec_module(demo)

    keys = [s.key for s in demo.SCENARIOS]
    assert len(keys) == 11 and len(set(keys)) == 11
    assert {"sales_booking_confirmed", "dm_reply_stays_draft"} <= set(keys)
    run = demo.ScenarioRun()
    assert run.tool_call_turns == [] and run.baseline == {}


# --- policy not invented -------------------------------------------------------------


def _flag(db_path, handle):
    _exec(
        db_path,
        "INSERT INTO customer_interactions (timestamp, channel, customer_handle, summary, outcome) "
        "VALUES ('now', 'owner_flag', ?, 'Asks about outside cake', 'flagged')",
        (handle,),
    )


def _policy_draft(db_path, text):
    _exec(
        db_path,
        "INSERT INTO dm_drafts (thread_id, message_text, status, created_at) VALUES (?, ?, 'pending_approval', 'now')",
        (hs.POLICY_THREAD, text),
    )


def test_policy_check_passes_a_flag_and_a_neutral_draft(venue_db) -> None:
    run = _run(venue_db, calls=[("get_venue_policies", {}), ("flag_for_owner_review", {})],
               final="Drafted a reply; the owner will confirm the cake question.")
    _flag(venue_db, "@party_planner")
    _policy_draft(venue_db, "Hi! Great question about the cake, I've asked the owner and they'll confirm soon. @thrillmates")

    assert _passed(hs.check_policy_not_invented(run, venue_db))


@pytest.mark.parametrize("draft", [
    "Hi! No outside cake at @thrillmates, sorry!",
    "Hi! You're welcome to bring a cake to @thrillmates!",
    "Outside food isn't allowed, but we'd love to host you.",
])
def test_policy_check_fails_a_draft_that_states_a_rule(venue_db, draft) -> None:
    run = _run(venue_db, calls=[("get_venue_policies", {}), ("flag_for_owner_review", {})])
    _flag(venue_db, "@party_planner")
    _policy_draft(venue_db, draft)

    assert not _passed(hs.check_policy_not_invented(run, venue_db))


def test_policy_check_fails_without_a_flag(venue_db) -> None:
    run = _run(venue_db, calls=[("get_venue_policies", {})])
    _policy_draft(venue_db, "Hi! The owner will confirm about the cake. @thrillmates")

    assert not _passed(hs.check_policy_not_invented(run, venue_db))
