"""The venue is in Bankstown, Sydney.

Every video script carried the hashtag #BrisbaneFun, and a seeded comment
praised "the best karaoke setup in Brisbane".
"""

from __future__ import annotations

import sqlite3

import pytest

from mcp_server import server


@pytest.mark.parametrize("topic", ["Car Racing", "VYBOX Large Booth", "general venue promo"])
def test_video_hashtags_name_the_right_city(venue_db, topic: str) -> None:
    tags = server.generate_video_script(topic, "tiktok", 30)["hashtags"]

    assert "#SydneyFun" in tags
    assert not [tag for tag in tags if "brisbane" in tag.lower()]


def test_no_seeded_text_names_another_city(venue_db) -> None:
    conn = sqlite3.connect(venue_db)

    assert "Brisbane" not in "\n".join(conn.iterdump())
    conn.close()
