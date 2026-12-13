"""Small things seen while clicking through the app.

1. The DM drafts table put the drafted reply last, off screen to the
   right: the owner had to scroll sideways to read the reply they were
   about to send.
2. Clicking a draft row did nothing; the owner had to type the ID.
3. The claim guard turned "I've also logged the escalations" into
   "I've also recommended for logging the escalations": its in-place
   rewrite only knew "I've logged" with nothing in between.
"""

from types import SimpleNamespace

from agents.common.claim_verifier import find_claims, rewrite_response


def test_drafted_reply_comes_before_the_customer_message(venue_db) -> None:
    import app
    from mcp_server import server

    server.draft_instagram_dm_reply(thread_id="thread_1", message_text="Hi! 360 Flight is $25 per person.")

    row = app.refresh_dm_drafts()[0]

    assert row[2] == "Hi! 360 Flight is $25 per person."
    assert "360 Flight" in row[3] and row[3] != row[2]  # the customer's own message


def test_clicking_a_draft_row_fills_in_its_id() -> None:
    import app

    evt = SimpleNamespace(index=[1, 2], row_value=[7, "@user1", "Hi!", "How much?"])

    assert app.on_dm_row_select(evt) == 7


def test_clicking_an_empty_table_does_nothing() -> None:
    import app

    assert app.on_dm_row_select(SimpleNamespace(index=None, row_value=None)) is None


def test_guard_rewrite_reads_naturally_with_also_or_already() -> None:
    for text in ("Done. I've also logged the escalations.", "I have already flagged this for the owner."):
        fixed = rewrite_response(text, find_claims(text, []))

        assert "recommended for" not in fixed, fixed
        assert "I recommend" in fixed, fixed
