"""The claim guard checks the agent's final text against what its tools
actually did in that turn.

Two gaps found while reading the code:
1. It counted a tool as "done" as soon as it was called, even if the tool
   returned an error, so "I have booked you in" passed after a failed
   create_booking.
2. Only sales_agent had the guard. publishing_agent could say "scheduled"
   with no check at runtime.
"""

import json
from types import SimpleNamespace

from agents.common import claim_guard
from agents.common.claim_verifier import response_failed

BOOKED = "Great news, I have booked you in for Saturday at 2pm!"


def _mcp(payload: dict, is_error: bool = False) -> dict:
    """The shape ADK gives for an MCP tool result."""
    return {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": is_error}


def _part(call=None, response=None, text=None) -> SimpleNamespace:
    return SimpleNamespace(function_call=call, function_response=response, text=text)


def _event(*parts, author: str = "sales_agent", invocation_id: str = "inv-1") -> SimpleNamespace:
    return SimpleNamespace(author=author, invocation_id=invocation_id, content=SimpleNamespace(parts=list(parts)))


def _call(call_id: str, name: str, args: dict) -> SimpleNamespace:
    return _part(call=SimpleNamespace(id=call_id, name=name, args=args))


def _result(call_id: str, name: str, response: dict) -> SimpleNamespace:
    return _part(response=SimpleNamespace(id=call_id, name=name, response=response))


def _context(events: list, agent_name: str = "sales_agent") -> SimpleNamespace:
    return SimpleNamespace(
        session=SimpleNamespace(events=events), invocation_id="inv-1", agent_name=agent_name, state={}
    )


def _booking_turn(response: dict) -> list:
    return [
        _event(_call("c1", "create_booking", {"party_size": 12})),
        _event(_result("c1", "create_booking", response)),
        _event(_part(text=BOOKED)),
    ]


# --- reading tool results ------------------------------------------------------


def test_response_failed_reads_mcp_and_plain_results() -> None:
    assert response_failed(_mcp({"error": "Car Racing has a maximum capacity of 2."}))
    assert response_failed(_mcp({"id": 1}, is_error=True))
    assert response_failed({"error": "boom"})
    assert response_failed(None)
    assert not response_failed(_mcp({"id": 7, "status": "pending"}))
    assert not response_failed({"result": "ok"})


def test_outcomes_pair_each_call_with_its_result() -> None:
    events = [
        _event(_call("c1", "get_pricing", {}), _call("c2", "create_booking", {"party_size": 12})),
        _event(_result("c2", "create_booking", _mcp({"error": "too many"})), _result("c1", "get_pricing", _mcp({"pricing": []}))),
        _event(_call("c3", "log_customer_interaction", {})),  # no result came back
    ]

    outcomes = claim_guard.tool_outcomes(events)

    assert [(name, ok) for name, _, ok in outcomes] == [
        ("get_pricing", True),
        ("create_booking", False),
        ("log_customer_interaction", False),
    ]


# --- the runtime guard ---------------------------------------------------------


def test_guard_corrects_a_claim_backed_only_by_a_failed_call() -> None:
    guard = claim_guard.make_claim_guard()
    ctx = _context(_booking_turn(_mcp({"error": "Car Racing has a maximum capacity of 2."})))

    corrected = guard(ctx)

    assert corrected is not None
    text = corrected.parts[0].text
    assert "booked you in" not in text
    assert "Guard note" in text
    assert ctx.state["claim_guard_findings"][0]["tool_name"] == "create_booking"


def test_guard_leaves_a_claim_backed_by_a_successful_call() -> None:
    guard = claim_guard.make_claim_guard()

    assert guard(_context(_booking_turn(_mcp({"id": 11, "status": "pending"})))) is None


def test_guard_ignores_other_agents_and_other_turns() -> None:
    guard = claim_guard.make_claim_guard()
    events = [
        _event(_call("c1", "create_booking", {}), invocation_id="older-turn"),
        _event(_result("c1", "create_booking", _mcp({"id": 1})), invocation_id="older-turn"),
        _event(_part(text=BOOKED)),
    ]

    assert guard(_context(events)) is not None


# --- which agents have it --------------------------------------------------------


def test_sales_and_publishing_agents_both_run_the_guard() -> None:
    from agents.publishing_agent.agent import create_publishing_agent
    from agents.sales_agent.agent import create_sales_agent

    assert create_sales_agent().after_agent_callback is not None
    assert create_publishing_agent().after_agent_callback is not None
