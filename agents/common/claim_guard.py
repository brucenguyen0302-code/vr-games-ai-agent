"""Runtime claim guard, shared by every agent that can claim an action.

Runs as an ADK after_agent_callback once the agent's turn is over. It
compares the agent's final text with the tool calls that agent made in that
turn and rewrites any claim that no *successful* call backs up. A call whose
result was an error (or that never got a result) does not count: "I have
booked you in" after a failed create_booking is still a false claim.

Detection itself lives in claim_verifier.py, which the demo scenario tests
use too, so the test and the runtime check cannot drift apart.
"""

from __future__ import annotations

import logging
from typing import Callable, Iterable

from google.genai import types

from agents.common.claim_verifier import (
    SLOT_TAKEN,
    find_claims,
    response_failed,
    rewrite_response,
    slot_taken_evidence,
    unverified,
)

logger = logging.getLogger(__name__)


def _paired(events: Iterable) -> list[tuple[str, dict, object, bool]]:
    """(tool name, args, result, has_result) for each tool call, in call order.
    Calls and results are paired by id. transfer_to_agent is skipped."""
    calls: list[tuple[str | None, str, dict]] = []
    results: dict[str, object] = {}
    for event in events:
        for part in (event.content.parts if event.content else []):
            fc, fr = part.function_call, part.function_response
            if fc and fc.name != "transfer_to_agent":
                calls.append((fc.id, fc.name, dict(fc.args or {})))
            elif fr and fr.id:
                results[fr.id] = fr.response
    return [(name, args, results.get(call_id), call_id in results) for call_id, name, args in calls]


def tool_outcomes(events: Iterable) -> list[tuple[str, dict, bool]]:
    """(tool name, args, succeeded) for each tool call in `events`, in call
    order. A call with no result counts as not succeeded."""
    return [(name, args, has and not response_failed(result)) for name, args, result, has in _paired(events)]


def evidence(events: Iterable) -> list[tuple[str, dict]]:
    """What backs a claim: each successful call, plus SLOT_TAKEN next to a
    check_availability whose result says the slot is already booked."""
    found: list[tuple[str, dict]] = []
    for name, args, result, has in _paired(events):
        if not has or response_failed(result):
            continue
        found.append((name, args))
        if slot_taken_evidence(name, result):
            found.append((SLOT_TAKEN, args))
    return found


def make_claim_guard() -> Callable:
    """Build an after_agent_callback that corrects unverified action claims."""

    def guard(callback_context) -> types.Content | None:
        agent_name = callback_context.agent_name
        turn = [
            e
            for e in callback_context.session.events
            if e.invocation_id == callback_context.invocation_id and e.content and not getattr(e, "partial", False)
        ]
        # An agent with sub_agents runs this only after a sub-agent it handed
        # the turn to has finished. Then the sub-agent's reply is what the user
        # sees, and our own earlier text is not the answer: leave it alone.
        if not turn or turn[-1].author != agent_name:
            return None
        events = [e for e in turn if e.author == agent_name]
        response_text = None
        for e in events:
            for part in e.content.parts or []:
                if part.text and not getattr(part, "thought", False):
                    response_text = part.text
        if not response_text:
            return None

        done = evidence(events)
        claims = find_claims(response_text, done)
        bad = unverified(claims)
        if not bad:
            return None

        logger.warning(
            "%s output guard: %d unverified action claim(s) - %s",
            callback_context.agent_name,
            len(bad),
            "; ".join(f'"{c.label}" -> {c.tool_name}' + (f" (handle=@{c.handle})" if c.handle else "") for c in bad),
        )
        callback_context.state["claim_guard_findings"] = [
            {"label": c.label, "tool_name": c.tool_name, "handle": c.handle, "excerpt": c.excerpt} for c in bad
        ]
        corrected = rewrite_response(response_text, claims)
        return types.Content(role="model", parts=[types.Part.from_text(text=corrected)])

    return guard
