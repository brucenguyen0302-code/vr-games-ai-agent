"""Two wrong replies seen in a live test of "check again" on an approved post.

1. The post was scheduled in an earlier turn. This turn the agent only read
   its status, said it "has been scheduled", and the claim guard rewrote that
   true sentence into "It recommended for scheduling for Friday": wrong and
   ungrammatical. A successful status read now backs "has been scheduled",
   and a rewrite keeps the sentence grammatical.

2. The agent promised "It will be published automatically at that time".
   Nothing publishes a post automatically: a post goes live only when
   publish_instagram_post or publish_tiktok_post is called. The status tools
   now say so, and the guard corrects the promise.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

import owner_console

from agents.common.claim_verifier import find_claims, rewrite_response, unverified
from mcp_server import server

READ_STATUS = [("get_approval_status", {"approval_id": 1})]


def _in_two_days() -> str:
    """Always in the future: a fixed date breaks the test once it passes."""
    return (server._venue_now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")


def _rewrite(text: str, tools: list) -> str:
    return rewrite_response(text, find_claims(text, tools)).split("\n\n_(Guard note")[0]


# --- 1. a status read backs "has been scheduled" ------------------------------------


@pytest.mark.parametrize("text", [
    "It has been scheduled for Friday, 18 December at 7:00 PM.",
    "The post is scheduled for Friday at 7:00 PM.",
])
def test_a_status_read_backs_the_scheduled_state(text: str) -> None:
    assert unverified(find_claims(text, READ_STATUS)) == []


def test_get_scheduled_posts_also_backs_has_been_scheduled() -> None:
    text = "Your VYBOX post has been scheduled for Friday."

    assert unverified(find_claims(text, [("get_scheduled_posts", {})])) == []


def test_with_no_tool_call_the_claim_is_still_caught() -> None:
    assert unverified(find_claims("It has been scheduled for Friday.", []))


def test_a_status_read_does_not_back_i_scheduled() -> None:
    # "I've scheduled" says this turn did it: only schedule_post backs that.
    assert unverified(find_claims("I've scheduled the post for Friday.", READ_STATUS))


# --- 1b. rewrites stay grammatical ----------------------------------------------------


@pytest.mark.parametrize("text, expected", [
    ("It has been scheduled for Friday.", "It is not confirmed as scheduled for Friday."),
    ("The post is scheduled for Friday.", "The post is not confirmed as scheduled for Friday."),
    ("Your table was booked for 3pm.", "Your table is not confirmed as booked for 3pm."),
    ("They have been booked for Saturday.", "They are not confirmed as booked for Saturday."),
    ("It's already scheduled for Friday.", "It's not confirmed as scheduled for Friday."),
    ("I've booked you in for Saturday.", "I have not booked you in for Saturday."),
])
def test_unbacked_claims_are_rewritten_into_full_sentences(text: str, expected: str) -> None:
    assert _rewrite(text, []) == expected


# --- 2. no promise of automatic publishing -------------------------------------------


@pytest.mark.parametrize("text", [
    "It will be published automatically at that time.",
    "Your post will automatically be published on Friday.",
    "It will go live automatically at 7pm.",
    "The post will be posted automatically.",
])
def test_a_promise_of_automatic_publishing_is_caught(text: str) -> None:
    claims = unverified(find_claims(text, [("get_approval_status", {}), ("publish_instagram_post", {})]))

    assert [c.tool_name for c in claims] == ["auto_publish"]


def test_the_promise_is_corrected() -> None:
    assert _rewrite("It will be published automatically at that time.", []) == (
        "It will not be published automatically at that time."
    )


def test_publishing_on_request_is_not_a_promise() -> None:
    assert find_claims("Once approved, I can publish it whenever you ask.", []) == []


# --- 2b. the status tools say an approved post does not publish itself --------------


@pytest.fixture
def approved_post(venue_db) -> tuple[int, int]:
    post = server.schedule_post(
        platform="instagram", image_path="test.png",
        caption="VYBOX Friday! @thrillmates", scheduled_datetime=_in_two_days(),
    )
    approval = server.request_approval(post["id"])
    owner_console.decide_approval(approval["approval_id"], "approved", "")  # the owner approves
    return post["id"], approval["approval_id"]


def test_approval_status_says_an_approved_post_is_not_published_automatically(approved_post) -> None:
    _, approval_id = approved_post

    result = server.get_approval_status(approval_id)

    assert result["linked_post"]["status"] == "approved"
    assert "not published automatically" in result["publishing"]


def test_scheduled_posts_say_it_too_when_one_is_approved(approved_post) -> None:
    assert "not published automatically" in server.get_scheduled_posts()["publishing"]


def test_no_publishing_note_while_nothing_is_approved(venue_db) -> None:
    post = server.schedule_post(
        platform="instagram", image_path="test.png",
        caption="VYBOX Friday! @thrillmates", scheduled_datetime=_in_two_days(),
    )
    approval = server.request_approval(post["id"])

    assert "publishing" not in server.get_approval_status(approval["approval_id"])
    assert "publishing" not in server.get_scheduled_posts()
