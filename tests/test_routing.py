"""Every new user message starts at the orchestrator.

Live test: after scheduling a post, "How much is the 360 Flight for 2
people?" went to publishing_agent, which refused it as out of scope. ADK
gives a new message to the agent that replied last, as long as that agent
can still transfer back to its parent. The three specialists now cannot, so
the Runner falls back to the orchestrator, which routes every message.

A specialist can still hand work to a peer (publishing_agent ->
sales_agent) inside the same turn.
"""

from __future__ import annotations

import pytest
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService, Session
from google.genai import types

from agents.orchestrator.agent import create_orchestrator_agent

SPECIALISTS = ("sales_agent", "content_agent", "publishing_agent")


@pytest.fixture(scope="module")
def root():
    return create_orchestrator_agent()


def _event(author: str, text: str = "", transfer_to: str | None = None) -> Event:
    part = (
        types.Part.from_function_call(name="transfer_to_agent", args={"agent_name": transfer_to})
        if transfer_to
        else types.Part.from_text(text=text)
    )
    return Event(author=author, invocation_id="inv-1", content=types.Content(role="model", parts=[part]))


def _next_agent(root, *events: Event) -> str:
    session = Session(id="s", app_name="app", user_id="u", events=[
        Event(author="user", invocation_id="inv-1", content=types.Content(role="user", parts=[types.Part.from_text(text="hi")])),
        *events,
    ])
    runner = Runner(app_name="app", agent=root, session_service=InMemorySessionService())
    return runner._find_agent_to_run(session, root).name


@pytest.mark.parametrize("name", SPECIALISTS)
def test_specialists_cannot_keep_the_next_turn(root, name: str) -> None:
    assert root.find_sub_agent(name).disallow_transfer_to_parent is True


@pytest.mark.parametrize("name", SPECIALISTS)
def test_specialists_can_still_hand_work_to_a_peer(root, name: str) -> None:
    assert root.find_sub_agent(name).disallow_transfer_to_peers is False


def test_after_publishing_replies_the_next_message_goes_to_the_orchestrator(root) -> None:
    nxt = _next_agent(
        root,
        _event("orchestrator", transfer_to="publishing_agent"),
        _event("publishing_agent", "Your post is awaiting owner approval (Post ID: 2)."),
    )

    assert nxt == "orchestrator"


def test_after_an_image_sub_agent_replies_it_still_goes_to_the_orchestrator(root) -> None:
    nxt = _next_agent(
        root,
        _event("orchestrator", transfer_to="content_agent"),
        _event("content_agent", transfer_to="image_agent"),
        _event("image_agent", "Saved generated/vr_slide_promo.png"),
    )

    assert nxt == "orchestrator"


def test_publishing_hands_pricing_to_sales_instead_of_refusing(root) -> None:
    from agents.publishing_agent.agent import PUBLISHING_AGENT_INSTRUCTION as instruction

    assert "say so rather than answering" not in instruction
    assert "sales_agent" in instruction
