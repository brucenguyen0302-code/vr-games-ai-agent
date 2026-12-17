"""schedule_post finds the image in generated/.

A live run passed image_path="generated/vybox_post.png" (a path relative to
the project, as a person would write it). The tool added its own
"generated/" in front and looked for generated/generated/vybox_post.png.

The stored path is relative to the project ("generated/x.png"), like the
one generate_image returns. A full path put this machine's folders into the
model's context and into the public transcripts. The owner's Gradio tab
finds the file from the relative path with chat_images.resolve_generated.
"""

from datetime import timedelta
from pathlib import Path
from typing import Callable

import pytest

import chat_images
from mcp_server import server

CAPTION = "Race night at Innoviz Crown! @thrillmates"


def _schedule(image_path: str) -> dict:
    when = (server._venue_now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")
    return server.schedule_post(platform="instagram", image_path=image_path, caption=CAPTION, scheduled_datetime=when)


@pytest.mark.parametrize("image_path", ["test.png", "generated/test.png", "./generated/test.png"])
def test_image_is_found_however_the_path_is_written(venue_db, image_path: str) -> None:
    result = _schedule(image_path)

    assert "error" not in result, result


def test_absolute_path_from_generate_image_still_works(venue_db) -> None:
    result = _schedule(str(venue_db.parent / "generated" / "test.png"))

    assert "error" not in result, result


@pytest.mark.parametrize("image_path", ["test.png", "generated/test.png", "ABSOLUTE"])
def test_stored_and_returned_path_is_relative(venue_db, db_value: Callable, image_path: str) -> None:
    if image_path == "ABSOLUTE":
        image_path = str(venue_db.parent / "generated" / "test.png")
    result = _schedule(image_path)

    stored = db_value("SELECT image_path FROM scheduled_posts WHERE id = ?", (result["id"],))

    assert stored == "generated/test.png"
    assert result["image_path"] == "generated/test.png"


def test_the_owner_tab_still_finds_the_stored_image(venue_db, db_value: Callable) -> None:
    post_id = _schedule("generated/test.png")["id"]

    stored = db_value("SELECT image_path FROM scheduled_posts WHERE id = ?", (post_id,))

    found = chat_images.resolve_generated(stored, server.PROJECT_ROOT)
    assert found is not None and found.is_file()


@pytest.mark.parametrize("image_path", ["../venue.db", "generated/../venue.db", "/etc/hosts"])
def test_paths_outside_generated_are_still_refused(venue_db, image_path: str) -> None:
    result = _schedule(image_path)

    assert "generated/" in result.get("error", ""), result
