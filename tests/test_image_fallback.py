"""
generate_image when the real image service fails.

The tool already saved a placeholder image, but it also handed the model
the raw provider error ("402 Payment Required ... billing"). The model read
that as "the image failed" and told the user so, even though a file existed.

The result must say plainly that an image was saved, and the raw provider
error must stay in the server log, not in what the model reads.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from mcp_server import server

BILLING_ERROR = "402 Client Error: Payment Required for url: https://router.huggingface.co (billing)"


@pytest.fixture
def failing_hf(venue_db, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def _boom(prompt: str, path: Path) -> dict:
        raise RuntimeError(BILLING_ERROR)

    monkeypatch.setattr(server, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(server, "IMAGE_PROVIDER", "huggingface")
    monkeypatch.setattr(server, "_generate_image_hf", _boom)
    return tmp_path


def _generate() -> dict:
    return server.generate_image("person on the VR Slide, mid-air", "vr_slide_promo")


def test_fallback_still_saves_an_image(failing_hf: Path) -> None:
    result = _generate()

    assert "error" not in result
    assert (failing_hf / result["path"]).is_file()  # the path is relative to the project
    assert result["provider"] == "placeholder"


def test_provider_error_text_is_not_shown_to_the_model(failing_hf: Path) -> None:
    result = _generate()
    text = str(result).lower()

    assert "hf_error" not in result
    for word in ("402", "payment", "billing"):
        assert word not in text


def test_result_tells_the_model_the_image_was_saved(failing_hf: Path) -> None:
    note = _generate()["note"].lower()

    assert "placeholder" in note
    assert "saved" in note


def test_provider_error_is_logged_for_the_owner(failing_hf: Path, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger=server.logger.name):
        _generate()

    assert BILLING_ERROR in caplog.text


def test_real_images_have_no_note(venue_db, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def _ok(prompt: str, path: Path) -> dict:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"png")
        return {"provider": "huggingface", "bytes": 3}

    monkeypatch.setattr(server, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(server, "IMAGE_PROVIDER", "huggingface")
    monkeypatch.setattr(server, "_generate_image_hf", _ok)

    result = _generate()

    assert result["provider"] == "huggingface"
    assert "note" not in result
