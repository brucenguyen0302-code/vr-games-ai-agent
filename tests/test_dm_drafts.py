"""DM replies go out only after a person approves them.

Before this change, reply_instagram_dm sent the reply straight away (the
real send was still a stub). An agent misled by a customer's message could
have messaged customers with no one checking. Now the agent can only save a
draft; owner_console.py or the Gradio owner tab sends or discards it.
"""

import asyncio
import sqlite3
import importlib.util
import sys
from pathlib import Path
from typing import Callable

import pytest

import owner_console
from mcp_server import server

THREAD = "thread_1"  # seeded by data/init_db.py
REPLY = "Hi! 360 Flight is $25 per person. See you soon!"


def _draft(text: str = REPLY, thread: str = THREAD) -> dict:
    return server.draft_instagram_dm_reply(thread_id=thread, message_text=text)


def _outbound_count(db_value: Callable) -> int:
    return db_value("SELECT COUNT(*) FROM instagram_messages WHERE direction = 'outbound'")


def _inbound_replied(db_value: Callable) -> int:
    return db_value(
        "SELECT replied FROM instagram_messages WHERE thread_id = ? AND direction = 'inbound'", (THREAD,)
    )


# --- the agent side: drafts only ---------------------------------------------


def test_draft_is_saved_but_nothing_is_sent(venue_db, db_value: Callable) -> None:
    before = _outbound_count(db_value)

    result = _draft()

    assert result["status"] == "pending_approval", result
    assert result["sent"] is False
    assert db_value("SELECT status FROM dm_drafts WHERE id = ?", (result["draft_id"],)) == "pending_approval"
    assert _outbound_count(db_value) == before
    assert _inbound_replied(db_value) == 0


def test_draft_refuses_unknown_thread(venue_db) -> None:
    assert "error" in _draft(thread="thread_does_not_exist")


def test_draft_refuses_text_that_fails_moderation(venue_db, db_value: Callable) -> None:
    result = _draft(text="This is crap, sorry")

    assert "error" in result
    assert db_value("SELECT COUNT(*) FROM dm_drafts") == 0


def test_draft_works_on_a_database_created_before_this_change(venue_db, db_value: Callable) -> None:
    with server._get_connection() as conn:
        conn.execute("DROP TABLE dm_drafts")

    result = _draft()

    assert result["status"] == "pending_approval", result


def test_agents_cannot_send_a_dm() -> None:
    tool_names = {t.name for t in asyncio.run(server.mcp.list_tools())}

    assert "draft_instagram_dm_reply" in tool_names
    assert "reply_instagram_dm" not in tool_names
    assert not {n for n in tool_names if "send" in n or n.startswith("owner_")}


def test_sales_agent_is_given_the_draft_tool_only() -> None:
    source = Path("agents/sales_agent/agent.py").read_text(encoding="utf-8")

    assert '"draft_instagram_dm_reply"' in source
    assert "reply_instagram_dm" not in source


# --- the owner side: send or discard -----------------------------------------


def test_owner_send_delivers_the_draft(venue_db, db_value: Callable) -> None:
    draft_id = _draft()["draft_id"]
    before = _outbound_count(db_value)

    result = server.owner_send_dm_draft(draft_id)

    assert result["status"] == "sent", result
    assert result["simulated"] is True
    assert db_value("SELECT status FROM dm_drafts WHERE id = ?", (draft_id,)) == "sent"
    assert _outbound_count(db_value) == before + 1
    assert _inbound_replied(db_value) == 1


def test_a_draft_is_sent_at_most_once(venue_db, db_value: Callable) -> None:
    draft_id = _draft()["draft_id"]
    server.owner_send_dm_draft(draft_id)
    before = _outbound_count(db_value)

    assert "error" in server.owner_send_dm_draft(draft_id)
    assert _outbound_count(db_value) == before


def test_discarded_draft_cannot_be_sent(venue_db, db_value: Callable) -> None:
    draft_id = _draft()["draft_id"]
    before = _outbound_count(db_value)

    assert server.owner_discard_dm_draft(draft_id)["status"] == "discarded"
    assert "error" in server.owner_send_dm_draft(draft_id)
    assert _outbound_count(db_value) == before
    assert _inbound_replied(db_value) == 0


def test_owner_lists_pending_drafts_with_the_customer_message(venue_db) -> None:
    draft_id = _draft()["draft_id"]

    pending = server.owner_list_dm_drafts()

    row = next(d for d in pending if d["id"] == draft_id)
    assert row["customer_handle"] == "@user1"
    assert "360 Flight" in row["customer_message"]
    assert row["message_text"] == REPLY


def test_owner_console_send_command(venue_db, db_value: Callable, capsys) -> None:
    draft_id = _draft()["draft_id"]

    owner_console.send_dm_draft(draft_id)

    assert "sent" in capsys.readouterr().out.lower()
    assert db_value("SELECT status FROM dm_drafts WHERE id = ?", (draft_id,)) == "sent"


def test_gradio_send_and_discard_actions(venue_db, db_value: Callable) -> None:
    import app

    sent_id = _draft()["draft_id"]
    discarded_id = _draft()["draft_id"]

    app.send_dm_action(sent_id)
    app.discard_dm_action(discarded_id)

    assert db_value("SELECT status FROM dm_drafts WHERE id = ?", (sent_id,)) == "sent"
    assert db_value("SELECT status FROM dm_drafts WHERE id = ?", (discarded_id,)) == "discarded"


# --- narration: a draft is not a sent reply ----------------------------------


def _claim_verifier():
    path = Path("agents/common/claim_verifier.py")
    spec = importlib.util.spec_from_file_location("claim_verifier_under_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("text", ["I've replied to @user1 with the price.", "I have sent your reply to the customer."])
def test_claiming_a_reply_was_sent_is_never_verified(text: str) -> None:
    cv = _claim_verifier()
    calls = [("draft_instagram_dm_reply", {"thread_id": THREAD, "message_text": REPLY})]

    assert cv.unverified(cv.find_claims(text, calls))


# --- review follow-ups ---------------------------------------------------------


def test_failed_delivery_leaves_the_draft_pending(venue_db, db_value: Callable, monkeypatch) -> None:
    """If the real Instagram send fails, nothing may be recorded as sent."""
    monkeypatch.setenv("IG_USER_ID", "test-user")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "test-token")

    def broken_send(*_args, **_kwargs):
        raise ConnectionError("Graph API unreachable")

    monkeypatch.setattr(server, "_send_dm_real", broken_send)
    draft_id = _draft()["draft_id"]
    before = _outbound_count(db_value)

    result = server.owner_send_dm_draft(draft_id)

    assert "error" in result
    assert db_value("SELECT status FROM dm_drafts WHERE id = ?", (draft_id,)) == "pending_approval"
    assert _outbound_count(db_value) == before
    assert _inbound_replied(db_value) == 0


def test_delivery_error_result_also_leaves_the_draft_pending(venue_db, db_value: Callable, monkeypatch) -> None:
    monkeypatch.setenv("IG_USER_ID", "test-user")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "test-token")
    monkeypatch.setattr(server, "_send_dm_real", lambda *a, **k: {"error": "rate limited by Instagram"})
    draft_id = _draft()["draft_id"]

    assert "error" in server.owner_send_dm_draft(draft_id)
    assert db_value("SELECT status FROM dm_drafts WHERE id = ?", (draft_id,)) == "pending_approval"


@pytest.mark.parametrize(
    "text",
    ["I have sent you the price list.", "I've sent the booking details to the owner for review."],
)
def test_sending_other_things_is_not_treated_as_a_dm_claim(text: str) -> None:
    cv = _claim_verifier()

    assert not [c for c in cv.find_claims(text, []) if c.tool_name == "owner_send_dm_draft"]


def test_owner_console_strips_terminal_control_characters(venue_db, capsys) -> None:
    conn = sqlite3.connect(venue_db)
    try:
        conn.execute(
            "INSERT INTO instagram_messages (direction, thread_id, sender_handle, message_text, timestamp, replied) "
            "VALUES ('inbound', 'thread_esc', '@esc', ?, '2026-12-02T10:00:00', 0)",
            ("hello\x1b[2J\x1b]0;pwned\x07 there",),
        )
        conn.commit()
    finally:
        conn.close()
    _draft(thread="thread_esc")

    owner_console.list_dm_drafts()

    out = capsys.readouterr().out
    assert "\x1b" not in out and "\x07" not in out
    assert "hello" in out and "there" in out
