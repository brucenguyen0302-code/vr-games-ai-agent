"""The agent reads the current state instead of repeating an earlier turn.

Live test: the agent drafted replies to 5 DMs, the owner sent all 5 from
the owner tab, and the same question in the same chat got "drafted replies
... awaiting your review" with no tool call. The owner acts outside the
chat, so the chat history goes stale.

Now get_instagram_dms says how many drafts are waiting for the owner, and
says plainly when nothing is unreplied. The sales and publishing prompts
tell the agent to read the current state before answering.
"""

from __future__ import annotations

import pytest

from mcp_server import server


def _reply_to_every_dm() -> int:
    """Draft a reply for each unreplied DM and send it, as the owner would."""
    threads = {m["thread_id"] for m in server.get_instagram_dms()["messages"]}
    for thread in threads:
        draft = server.draft_instagram_dm_reply(thread, "Thanks for your message! @thrillmates")
        assert "error" not in draft, draft
        server.owner_send_dm_draft(draft["draft_id"])
    return len(threads)


def test_no_unreplied_dms_is_said_plainly(venue_db) -> None:
    sent = _reply_to_every_dm()

    result = server.get_instagram_dms()

    assert result["messages"] == []
    assert result["drafts_waiting_for_owner"] == 0
    assert "no unreplied" in result["status"].lower()
    assert f"{sent} sent" in result["status"]


def test_waiting_drafts_are_counted(venue_db) -> None:
    thread = server.get_instagram_dms()["messages"][0]["thread_id"]
    server.draft_instagram_dm_reply(thread, "Thanks for your message! @thrillmates")

    result = server.get_instagram_dms()

    assert result["drafts_waiting_for_owner"] == 1


def test_unreplied_dms_get_no_empty_status(venue_db) -> None:
    result = server.get_instagram_dms()

    assert result["messages"]
    assert "status" not in result


@pytest.mark.parametrize("module", ["agents.sales_agent.agent", "agents.publishing_agent.agent"])
def test_prompts_require_reading_the_current_state(module: str) -> None:
    import importlib

    mod = importlib.import_module(module)
    text = getattr(mod, "INSTRUCTION", None) or getattr(mod, "PUBLISHING_AGENT_INSTRUCTION")

    assert "current state" in text.lower()
    assert "outside this chat" in text.lower()


# --- the first model call of a turn must read the current state ----------------------
#
# The prompt rule alone did not work: in a live rerun the agent still answered
# from memory with no tool call. So the first model call of each turn is
# forced to call a read tool (Gemini function calling mode ANY).

from types import SimpleNamespace  # noqa: E402

from google.adk.models.llm_request import LlmRequest  # noqa: E402
from google.genai import types  # noqa: E402

from agents.common.read_first import make_read_first  # noqa: E402

READS = ["get_instagram_dms", "get_upcoming_bookings"]


def _ctx(events: list, invocation_id: str = "turn-2") -> SimpleNamespace:
    return SimpleNamespace(session=SimpleNamespace(events=events), invocation_id=invocation_id, agent_name="sales_agent")


def _call_event(invocation_id: str, author: str = "sales_agent") -> SimpleNamespace:
    part = SimpleNamespace(function_call=SimpleNamespace(name="get_instagram_dms", args={}))
    return SimpleNamespace(invocation_id=invocation_id, author=author, content=SimpleNamespace(parts=[part]))


def _request() -> LlmRequest:
    from google.adk.tools.base_tool import BaseTool

    names = ["get_instagram_dms", "get_upcoming_bookings", "create_booking", "transfer_to_agent"]
    tools = {name: BaseTool(name=name, description=name) for name in names}
    return LlmRequest(config=types.GenerateContentConfig(temperature=0.2), tools_dict=tools)


def _mode(request: LlmRequest):
    tc = request.config.tool_config
    return tc.function_calling_config if tc else None


def test_the_first_model_call_of_a_turn_must_call_a_read_tool() -> None:
    request = _request()

    assert make_read_first(READS)(_ctx([_call_event("turn-1")]), request) is None

    fcc = _mode(request)
    assert fcc.mode == types.FunctionCallingConfigMode.ANY
    assert sorted(fcc.allowed_function_names) == ["get_instagram_dms", "get_upcoming_bookings", "transfer_to_agent"]
    assert request.config.temperature == 0.2  # the rest of the config is kept


def test_after_the_agent_has_called_a_tool_this_turn_it_is_free() -> None:
    request = _request()

    make_read_first(READS)(_ctx([_call_event("turn-2")]), request)

    assert _mode(request) is None


def test_another_agents_call_this_turn_does_not_count() -> None:
    request = _request()

    make_read_first(READS)(_ctx([_call_event("turn-2", author="orchestrator")]), request)

    assert _mode(request).mode == types.FunctionCallingConfigMode.ANY


def test_only_tools_the_request_offers_are_allowed() -> None:
    request = _request()

    make_read_first(READS + ["get_scheduled_posts"])(_ctx([]), request)

    assert "get_scheduled_posts" not in _mode(request).allowed_function_names


@pytest.mark.parametrize("factory", ["agents.sales_agent.agent:create_sales_agent", "agents.publishing_agent.agent:create_publishing_agent"])
def test_the_agents_use_read_first(factory: str) -> None:
    import importlib

    module, name = factory.split(":")
    agent = getattr(importlib.import_module(module), name)()

    assert getattr(agent.before_model_callback, "read_first", False) is True


def test_the_orchestrator_must_route_instead_of_answering_from_memory() -> None:
    # Live rerun: with read-first on the specialists, the orchestrator itself
    # answered "I have already completed the check..." with no transfer.
    from agents.orchestrator.agent import create_orchestrator_agent

    callback = create_orchestrator_agent().before_model_callback
    request = _request()

    callback(SimpleNamespace(session=SimpleNamespace(events=[]), invocation_id="t", agent_name="orchestrator"), request)

    assert _mode(request).allowed_function_names == ["transfer_to_agent"]
