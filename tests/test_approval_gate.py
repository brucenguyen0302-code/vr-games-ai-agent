"""Owner approval gate: a post may only go live through
pending_approval -> approved -> published, and a cancelled post must stay
cancelled whichever owner tool is used to decide.
"""

from contextlib import closing
from datetime import timedelta
from typing import Callable

import pytest

import owner_console
from mcp_server import server

CAPTION = "Race night at Innoviz Crown! @thrillmates"


def _in_two_days() -> str:
    """Always in the future: a fixed date breaks the test once it passes."""
    return (server._venue_now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")


def _schedule_and_request() -> tuple[int, int]:
    post = server.schedule_post(
        platform="instagram",
        image_path="test.png",
        caption=CAPTION,
        scheduled_datetime=_in_two_days(),
    )
    assert "error" not in post, post
    approval = server.request_approval(post["id"])
    assert approval["status"] == "approval_requested", approval
    return post["id"], approval["approval_id"]


def _approve_in_gradio(approval_id: int) -> str:
    import app  # imported lazily: pulls in gradio

    return app._decide_approval(approval_id, "approved", "")


def _approve_in_console(approval_id: int) -> None:
    owner_console.decide_approval(approval_id, "approved", "")


OWNER_APPROVE_PATHS = [
    pytest.param(_approve_in_console, id="owner_console"),
    pytest.param(_approve_in_gradio, id="gradio_tab"),
]


def test_happy_path_still_publishes(venue_db, db_value: Callable) -> None:
    post_id, approval_id = _schedule_and_request()

    _approve_in_console(approval_id)
    result = server.publish_instagram_post(post_id)

    assert result.get("status") == "published", result
    assert db_value("SELECT status FROM scheduled_posts WHERE id = ?", (post_id,)) == "published"


def test_cancel_closes_the_pending_approval(venue_db, db_value: Callable) -> None:
    post_id, approval_id = _schedule_and_request()

    server.cancel_scheduled_post(post_id, reason="staff changed their mind")

    assert db_value("SELECT status FROM approvals WHERE id = ?", (approval_id,)) != "pending"


@pytest.mark.parametrize("approve", OWNER_APPROVE_PATHS)
def test_owner_cannot_revive_a_cancelled_post(
    venue_db, db_value: Callable, approve: Callable
) -> None:
    post_id, approval_id = _schedule_and_request()
    server.cancel_scheduled_post(post_id, reason="staff changed their mind")

    approve(approval_id)

    assert db_value("SELECT status FROM scheduled_posts WHERE id = ?", (post_id,)) == "cancelled"
    assert "error" in server.publish_instagram_post(post_id)


@pytest.mark.parametrize("approve", OWNER_APPROVE_PATHS)
def test_stale_approval_cannot_revive_a_cancelled_post(
    venue_db, db_value: Callable, approve: Callable
) -> None:
    """Defence in depth: even if an approval row is left pending (for example
    by a database written before this fix), approving it must not move a
    post that is no longer pending_approval."""
    post_id, approval_id = _schedule_and_request()
    server.cancel_scheduled_post(post_id, reason="staff changed their mind")
    with closing(server._get_connection()) as conn:  # simulate the old, unfixed cancel
        conn.execute("UPDATE approvals SET status = 'pending' WHERE id = ?", (approval_id,))
        conn.commit()

    approve(approval_id)

    assert db_value("SELECT status FROM scheduled_posts WHERE id = ?", (post_id,)) == "cancelled"
    # The refused approval is closed, so it no longer shows as pending to the owner.
    assert db_value("SELECT status FROM approvals WHERE id = ?", (approval_id,)) == "rejected"
