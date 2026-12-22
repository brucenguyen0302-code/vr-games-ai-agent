"""Two gaps in the publishing tools.

1. With Instagram credentials set, publish_instagram_post sent Instagram a
   hard-coded https://example.com/mock-image.png, not the post's image.
   Instagram fetches images from a public URL and the project has nowhere to
   host one, so the tool now refuses instead.
2. request_approval called twice put the same post in the owner's queue twice.
"""

from __future__ import annotations

import sqlite3
import urllib.request
from datetime import timedelta

import pytest

import owner_console
from mcp_server import server


def _schedule() -> int:
    when = (server._venue_now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")
    return server.schedule_post("instagram", "Race night! @thrillmates", "test.png", when)["id"]


def _status(db_path, post_id: int) -> str:
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute("SELECT status FROM scheduled_posts WHERE id = ?", (post_id,)).fetchone()[0]
    finally:
        conn.close()


@pytest.fixture
def approved_post(venue_db) -> int:
    post_id = _schedule()
    owner_console.decide_approval(server.request_approval(post_id)["approval_id"], "approved", "")
    return post_id


# --- 1. real Instagram publishing -----------------------------------------------------


def test_with_credentials_nothing_is_sent_and_the_post_stays_approved(venue_db, approved_post, monkeypatch) -> None:
    sent: list = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: sent.append(a))
    monkeypatch.setenv("IG_USER_ID", "test-user")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "test-token")

    result = server.publish_instagram_post(approved_post)

    assert "not published" in result["error"].lower()
    assert "public" in result["error"]  # says why: the image has no public URL
    assert sent == []
    assert _status(venue_db, approved_post) == "approved"


def test_without_credentials_publishing_is_still_simulated(venue_db, approved_post, monkeypatch) -> None:
    monkeypatch.delenv("IG_USER_ID", raising=False)
    monkeypatch.delenv("IG_ACCESS_TOKEN", raising=False)

    result = server.publish_instagram_post(approved_post)

    assert result["simulated"] is True
    assert _status(venue_db, approved_post) == "published"


# --- 2. one open request per post -------------------------------------------------------


def test_asking_twice_returns_the_open_request(venue_db) -> None:
    post_id = _schedule()

    first = server.request_approval(post_id)
    second = server.request_approval(post_id)

    assert second["approval_id"] == first["approval_id"]
    assert second["status"] == "approval_requested"
    assert second["already_requested"] is True
    conn = sqlite3.connect(venue_db)
    assert conn.execute("SELECT COUNT(*) FROM approvals WHERE item_id = ?", (post_id,)).fetchone()[0] == 1
    conn.close()


def test_two_posts_get_their_own_requests(venue_db) -> None:
    first, second = server.request_approval(_schedule()), server.request_approval(_schedule())

    assert first["approval_id"] != second["approval_id"]
