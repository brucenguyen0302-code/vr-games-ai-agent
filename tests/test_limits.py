"""Two limits that protect the owner and the API quota.

1. Pending DM drafts had no cap. An agent looping on "draft a reply" could
   fill the owner's queue with hundreds of drafts for one customer.
2. Rate limits lived in a dict inside the MCP server process. Every agent
   starts its own server process, and a restart cleared the dict, so "10
   publishes per hour" was really "10 per process, until it restarts".
   The call log now lives in SQLite, shared by every process.
"""

import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from mcp_server import server

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _draft(thread: str = "thread_1", text: str = "Hi! 360 Flight is $25 per person.") -> dict:
    return server.draft_instagram_dm_reply(thread_id=thread, message_text=text)


# --- pending DM drafts -------------------------------------------------------------


def test_a_thread_holds_at_most_three_pending_drafts(venue_db, db_value) -> None:
    for _ in range(3):
        assert "error" not in _draft()

    refused = _draft()

    assert "error" in refused
    assert "pending" in refused["error"] and "owner" in refused["error"]
    assert db_value("SELECT COUNT(*) FROM dm_drafts WHERE thread_id = 'thread_1'") == 3


def test_the_owner_clearing_a_draft_makes_room(venue_db) -> None:
    ids = [_draft()["draft_id"] for _ in range(3)]
    server.owner_discard_dm_draft(ids[0])

    assert "error" not in _draft()


def test_all_threads_together_have_a_cap(venue_db, monkeypatch) -> None:
    monkeypatch.setattr(server, "_DM_DRAFTS_MAX_PENDING", 2)
    assert "error" not in _draft("thread_1")
    assert "error" not in _draft("thread_2", "Hi! Outside cake is fine.")

    refused = _draft("thread_3", "Hi! We open Wednesday to Sunday.")

    assert "error" in refused and "pending" in refused["error"]


# --- rate limits stored in SQLite ---------------------------------------------------


@pytest.fixture
def publish_limit_two(monkeypatch):
    monkeypatch.setitem(server._RATE_LIMITS, "publish_instagram_post", 2)


def test_rate_limit_refuses_the_call_over_the_limit(venue_db, db_value, publish_limit_two) -> None:
    assert server._check_rate_limit("publish_instagram_post") is None
    assert server._check_rate_limit("publish_instagram_post") is None

    refused = server._check_rate_limit("publish_instagram_post")

    assert refused["rate_limited"] is True
    assert db_value("SELECT COUNT(*) FROM tool_call_log WHERE tool_name = 'publish_instagram_post'") == 2


def test_calls_older_than_an_hour_do_not_count(venue_db, publish_limit_two) -> None:
    server._check_rate_limit("publish_instagram_post")  # creates the log table
    conn = sqlite3.connect(venue_db)
    old = time.time() - 4000
    conn.executemany(
        "INSERT INTO tool_call_log (tool_name, called_at) VALUES (?, ?)",
        [("publish_instagram_post", old), ("publish_instagram_post", old)],
    )
    conn.commit()
    conn.close()

    assert server._check_rate_limit("publish_instagram_post") is None


def test_the_limit_is_shared_with_another_server_process(venue_db, publish_limit_two) -> None:
    """Each agent runs its own MCP server process. The second process must
    see the calls the first one made."""
    assert server._check_rate_limit("publish_instagram_post") is None
    assert server._check_rate_limit("publish_instagram_post") is None

    code = (
        "import json; from mcp_server import server; "
        "print(json.dumps(server._check_rate_limit('publish_instagram_post')))"
    )
    env = {**os.environ, "VENUE_DB_PATH": str(venue_db), "RATE_LIMIT_PUBLISH_PER_HOUR": "2"}
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=PROJECT_ROOT, env=env, capture_output=True, text=True, timeout=60
    )

    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result is not None and result["rate_limited"] is True, out.stderr[-2000:]


def test_a_broken_call_log_refuses_the_call(venue_db, monkeypatch, tmp_path) -> None:
    """If the log cannot be read, refuse: a limit that fails open is no limit."""
    monkeypatch.setattr(server, "DB_PATH", tmp_path)  # a folder, not a database file

    refused = server._check_rate_limit("publish_instagram_post")

    assert refused["rate_limited"] is True
    assert "refused" in refused["error"]


def test_reseeding_the_database_clears_the_call_log(venue_db, publish_limit_two) -> None:
    """The demo reseeds the database before every scenario. The call log
    survived the reseed, so draft calls from earlier scenarios added up and
    one eval run was refused by the rate limit, not by anything it did."""
    import importlib.util

    server._check_rate_limit("publish_instagram_post")
    server._check_rate_limit("publish_instagram_post")
    assert server._check_rate_limit("publish_instagram_post")["rate_limited"] is True

    spec = importlib.util.spec_from_file_location("init_db_reseed", PROJECT_ROOT / "data" / "init_db.py")
    init_db = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(init_db)
    init_db.DB_PATH = str(venue_db)
    init_db.main()

    assert server._check_rate_limit("publish_instagram_post") is None
