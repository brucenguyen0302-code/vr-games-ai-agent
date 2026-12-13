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
