"""Find the images a chat turn generated, so the chat can show them.

generate_image saves a file under generated/ and returns its path relative
to the project ("generated/x.png"). A visitor on a hosted Space cannot open
a server path, so the chat shows the image itself under the agent's reply.

Only files that exist inside generated/ are ever shown: a path from a tool
result is data, and "../data/venue.db" must not reach the browser.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

IMAGE_TOOL = "generate_image"
GENERATED_DIR = "generated"


def resolve_generated(path: str, root: Path) -> Path | None:
    """The file `path` names inside root/generated, or None if it is not one.

    Accepts "generated/x.png", "x.png" and the old full paths, which rows
    already in scheduled_posts may hold.
    """
    if not path:
        return None
    base = (root / GENERATED_DIR).resolve()
    candidate = Path(path)
    if not candidate.is_absolute():
        parts = [p for p in candidate.parts if p != "."]
        if parts and parts[0] == GENERATED_DIR:
            parts = parts[1:]
        candidate = base.joinpath(*parts)
    resolved = candidate.resolve()
    if not resolved.is_relative_to(base) or not resolved.is_file():
        return None
    return resolved


def _payload(response: Any) -> dict:
    """The JSON a tool returned, from a plain dict or an MCP result."""
    if not isinstance(response, dict):
        return {}
    if response.get("isError"):
        return {}
    for part in response.get("content") or []:
        if isinstance(part, dict) and part.get("type") == "text":
            try:
                data = json.loads(part.get("text") or "")
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(data, dict):
                return data
    return response if "content" not in response else {}


def images_in_event(event: Any, root: Path) -> list[Path]:
    """Images that a successful generate_image call in `event` saved."""
    content = getattr(event, "content", None)
    found: list[Path] = []
    for part in getattr(content, "parts", None) or []:
        response = getattr(part, "function_response", None)
        if response is None or response.name != IMAGE_TOOL:
            continue
        data = _payload(response.response)
        if "error" in data:
            continue
        image = resolve_generated(str(data.get("path") or ""), root)
        if image is not None:
            found.append(image)
    return found


def image_message(image: Path) -> dict:
    """A chat message that shows the image."""
    return {"role": "assistant", "content": {"path": str(image), "alt_text": image.name}}
