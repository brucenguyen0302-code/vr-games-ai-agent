"""A generated image shows up in the chat, with a short path.

Before: generate_image returned the full server path
("/Users/<name>/.../generated/x.png"). On a Hugging Face Space a visitor
cannot open that path, the image never appeared in the chat, and the path
showed the server's folder layout.

After: the tool returns "generated/x.png", and the chat adds the image
itself under the agent's reply. Only files inside generated/ are shown.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import app
import chat_images
from mcp_server import server


def _mcp(payload: dict, is_error: bool = False) -> dict:
    """The shape ADK gives for an MCP tool result."""
    return {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": is_error}


def _response_event(name: str, response: dict) -> SimpleNamespace:
    part = SimpleNamespace(
        text=None, function_call=None, function_response=SimpleNamespace(id="r1", name=name, response=response)
    )
    return SimpleNamespace(content=SimpleNamespace(parts=[part]))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "generated").mkdir()
    (tmp_path / "generated" / "vr_slide_promo.png").write_bytes(b"\x89PNG fake")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "venue.db").write_bytes(b"not an image")
    return tmp_path


# --- the tool returns a short path -------------------------------------------------


def test_generate_image_returns_a_path_relative_to_the_project(venue_db, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(server, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(server, "IMAGE_PROVIDER", "mock")

    result = server.generate_image("person on the VR Slide", "vr_slide_promo")

    assert result["path"] == "generated/vr_slide_promo.png"
    assert (tmp_path / result["path"]).is_file()
    assert str(tmp_path) not in json.dumps(result)


def test_placeholder_note_does_not_say_the_image_was_generated() -> None:
    note = server._PLACEHOLDER_NOTE.lower()

    assert "placeholder" in note and "saved" in note
    assert "image was created" not in note


# --- finding images in a turn -------------------------------------------------------


def test_an_image_from_generate_image_is_found(root) -> None:
    event = _response_event("generate_image", _mcp({"path": "generated/vr_slide_promo.png"}))

    assert chat_images.images_in_event(event, root) == [root / "generated" / "vr_slide_promo.png"]


def test_a_failed_generate_image_shows_nothing(root) -> None:
    event = _response_event("generate_image", _mcp({"error": "rate limited"}))

    assert chat_images.images_in_event(event, root) == []


def test_files_outside_generated_are_never_shown(root) -> None:
    for path in ("generated/../data/venue.db", str(root / "data" / "venue.db"), "/etc/passwd"):
        event = _response_event("generate_image", _mcp({"path": path}))
        assert chat_images.images_in_event(event, root) == [], path


def test_a_missing_file_is_not_shown(root) -> None:
    event = _response_event("generate_image", _mcp({"path": "generated/nope.png"}))

    assert chat_images.images_in_event(event, root) == []


def test_other_tools_are_ignored(root) -> None:
    event = _response_event("schedule_post", _mcp({"path": "generated/vr_slide_promo.png"}))

    assert chat_images.images_in_event(event, root) == []


def test_resolve_accepts_the_old_absolute_paths_inside_generated(root) -> None:
    # Rows already in scheduled_posts may hold a full path.
    full = str(root / "generated" / "vr_slide_promo.png")

    assert chat_images.resolve_generated(full, root) == root / "generated" / "vr_slide_promo.png"
    assert chat_images.resolve_generated("vr_slide_promo.png", root) == root / "generated" / "vr_slide_promo.png"


# --- the chat shows the image ------------------------------------------------------


class _ImageRunner:
    def __init__(self, events: list) -> None:
        self.events = events

    async def run_async(self, **kwargs):
        for event in self.events:
            yield event


def test_chat_shows_the_image_under_the_reply(root, monkeypatch) -> None:
    from google.adk.sessions import InMemorySessionService

    reply = SimpleNamespace(
        content=SimpleNamespace(parts=[SimpleNamespace(text="Saved generated/vr_slide_promo.png", function_call=None, function_response=None)]),
        author="content_director",
        actions=None,
    )
    tool_event = _response_event("generate_image", _mcp({"path": "generated/vr_slide_promo.png"}))
    tool_event.author = "image_agent"
    monkeypatch.setattr(app, "GOOGLE_API_KEY", "test-key")
    monkeypatch.setattr(app, "PROJECT_ROOT", root)
    monkeypatch.setattr(app, "_get_runner", lambda: _ImageRunner([tool_event, reply]))
    monkeypatch.setattr(app, "_session_service", InMemorySessionService())
    monkeypatch.setattr(app, "_render_trace_line", lambda event: [])

    history, *_ = asyncio.run(app.chat_respond("make an image", [], "s1"))

    assert history[-2] == {"role": "assistant", "content": "Saved generated/vr_slide_promo.png"}
    assert history[-1]["role"] == "assistant"
    assert history[-1]["content"]["path"] == str(root / "generated" / "vr_slide_promo.png")


def test_the_generated_folder_is_served_to_the_browser() -> None:
    assert str(app.PROJECT_ROOT / "generated") in app.gradio_allowed_paths()
