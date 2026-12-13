"""Shared fixtures: every test gets its own seeded SQLite database.

No model calls happen here. The MCP tools, owner_console and the Gradio
approval tab are plain Python functions over SQLite, so they can be tested
directly, quickly and for free.
"""

import importlib.util
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_IMAGE = PROJECT_ROOT / "docs" / "examples" / "car_racing_promo.png"


def pytest_configure(config: pytest.Config) -> None:
    """app.py seeds its database at import time. Point it at a throwaway
    file before any test imports it, so a fresh clone or CI run never
    creates or touches the real data/venue.db."""
    import_time_db = Path(tempfile.mkdtemp(prefix="venue_import_")) / "venue.db"
    os.environ["VENUE_DB_PATH"] = str(import_time_db)


def _load_init_db():
    spec = importlib.util.spec_from_file_location("init_db", PROJECT_ROOT / "data" / "init_db.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def venue_db(tmp_path, monkeypatch):
    """Seed a fresh database in tmp_path and point every module at it."""
    db_path = tmp_path / "venue.db"

    init_db = _load_init_db()
    monkeypatch.setattr(init_db, "DB_PATH", str(db_path))
    init_db.main()

    import app  # the Gradio owner tab writes approvals too
    import owner_console
    from mcp_server import server

    # Every module that opens the database must be redirected, or a test
    # silently reads and writes the real data/venue.db.
    for module in (server, owner_console, app):
        monkeypatch.setattr(module, "DB_PATH", db_path)
    monkeypatch.setattr(server, "PROJECT_ROOT", tmp_path)
    server._call_timestamps.clear()

    (tmp_path / "generated").mkdir()
    shutil.copy(EXAMPLE_IMAGE, tmp_path / "generated" / "test.png")

    return db_path


@pytest.fixture
def db_value(venue_db):
    """Read one value straight from the database, bypassing every tool."""

    def read(sql: str, params: tuple = ()):
        conn = sqlite3.connect(venue_db)
        try:
            row = conn.execute(sql, params).fetchone()
            return row[0] if row else None
        finally:
            conn.close()

    return read
