"""A lost connection gets a plain message, not a raw Python error.

Live test: the Mac's DNS dropped mid-turn and the chat showed
"⚠️ Something went wrong: [Errno 8] nodename nor servname provided, or not
known". The user cannot act on that. The chat now says the AI service could
not be reached; the raw error stays in the server log.
"""

from __future__ import annotations

import asyncio
import logging
import socket

import httpx
import pytest

import app

DNS_ERROR = "[Errno 8] nodename nor servname provided, or not known"


class _FailingRunner:
    def __init__(self, error: Exception) -> None:
        self.error = error

    async def run_async(self, **kwargs):
        raise self.error
        yield  # an async generator, like ADK's


def _chat(monkeypatch, error: Exception) -> str:
    from google.adk.sessions import InMemorySessionService

    monkeypatch.setattr(app, "GOOGLE_API_KEY", "test-key")
    monkeypatch.setattr(app, "_get_runner", lambda: _FailingRunner(error))
    monkeypatch.setattr(app, "_session_service", InMemorySessionService())
    history, *_ = asyncio.run(app.chat_respond("hi", [], "s1"))
    return history[-1]["content"]


def _wrapped(inner: Exception) -> Exception:
    """How ADK hands it on: a different error raised from the network one."""
    try:
        try:
            raise inner
        except Exception as exc:
            raise RuntimeError("Node execution failed") from exc
    except RuntimeError as outer:
        return outer


@pytest.mark.parametrize("error", [
    httpx.ConnectError(DNS_ERROR),
    socket.gaierror(8, "nodename nor servname provided, or not known"),
    httpx.ReadTimeout("timed out"),
    _wrapped(httpx.ConnectError(DNS_ERROR)),
])
def test_a_network_failure_gets_a_plain_message(monkeypatch, error: Exception) -> None:
    reply = _chat(monkeypatch, error)

    assert "can't reach the ai service" in reply.lower()
    assert "internet connection" in reply.lower()
    assert "Errno" not in reply and "nodename" not in reply


def test_the_raw_network_error_is_logged(monkeypatch, caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="app"):
        _chat(monkeypatch, httpx.ConnectError(DNS_ERROR))

    assert DNS_ERROR in caplog.text


def test_other_errors_keep_the_general_message(monkeypatch) -> None:
    reply = _chat(monkeypatch, ValueError("boom"))

    assert reply.startswith("⚠️ Something went wrong")
    assert "can't reach" not in reply.lower()
