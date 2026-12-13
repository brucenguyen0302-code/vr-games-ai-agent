"""app.py seeds a missing database. It must seed the file it checked,
never the default data/venue.db."""

from pathlib import Path

import app

REAL_DB = Path(__file__).resolve().parent.parent / "data" / "venue.db"


def test_ensure_db_seeds_the_configured_path_only(tmp_path, monkeypatch) -> None:
    target = tmp_path / "fresh" / "venue.db"
    target.parent.mkdir()
    monkeypatch.setattr(app, "DB_PATH", target)
    real_before = REAL_DB.stat().st_mtime_ns if REAL_DB.exists() else None

    app._ensure_db()

    assert target.exists()
    real_after = REAL_DB.stat().st_mtime_ns if REAL_DB.exists() else None
    assert real_after == real_before


def test_seed_bookings_fit_each_ride(venue_db) -> None:
    """The seed had a party of 2 booked on VR Slide, which seats 1: the
    data broke the rule the booking tool enforces."""
    import sqlite3

    conn = sqlite3.connect(venue_db)
    try:
        over = conn.execute(
            "SELECT b.customer_name, a.name FROM bookings b JOIN attractions a ON a.id = b.attraction_id "
            "WHERE b.party_size > a.capacity"
        ).fetchall()
    finally:
        conn.close()

    assert over == []
