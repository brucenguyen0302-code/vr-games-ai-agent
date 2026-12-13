"""schedule_post finds the image in generated/.

A live run passed image_path="generated/vybox_post.png" (a path relative to
the project, as a person would write it). The tool added its own
"generated/" in front and looked for generated/generated/vybox_post.png.
The stored path must stay the real absolute file, since the owner's
Gradio tab previews the image only if that path exists.
"""

from datetime import timedelta
from pathlib import Path
from typing import Callable

import pytest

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


def test_stored_path_points_at_the_real_file(venue_db, db_value: Callable) -> None:
    post_id = _schedule("generated/test.png")["id"]

    stored = db_value("SELECT image_path FROM scheduled_posts WHERE id = ?", (post_id,))

    assert Path(stored).is_absolute()
    assert Path(stored).is_file()


@pytest.mark.parametrize("image_path", ["../venue.db", "generated/../venue.db", "/etc/hosts"])
def test_paths_outside_generated_are_still_refused(venue_db, image_path: str) -> None:
    result = _schedule(image_path)

    assert "generated/" in result.get("error", ""), result
