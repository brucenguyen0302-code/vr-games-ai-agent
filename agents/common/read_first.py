"""Each turn starts by reading the current state.

Runs as an ADK before_model_callback. On an agent's first model call in a
turn it sets Gemini's function calling mode to ANY, limited to read-only
tools (and transfer_to_agent), so the model must look at the current state
before it answers. Later calls in the same turn are left alone.

Why: the owner sends DM drafts, approves posts and changes bookings outside
the chat, so the chat history goes stale. A prompt rule saying "read the
current state first" was not enough: in a live rerun the agent still
repeated an earlier turn's summary ("drafts pending the owner's approval")
with no tool call, after the owner had sent them all.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable

from google.genai import types

ROUTING_TOOL = "transfer_to_agent"


def _called_a_tool_this_turn(ctx: Any) -> bool:
    return any(
        event.invocation_id == ctx.invocation_id
        and event.author == ctx.agent_name
        and any(getattr(part, "function_call", None) for part in (event.content.parts if event.content else []) or [])
        for event in ctx.session.events
    )


def make_read_first(read_tools: Iterable[str]) -> Callable:
    """Build a before_model_callback that forces a read on a turn's first call."""
    wanted = frozenset(read_tools) | {ROUTING_TOOL}

    def read_first(callback_context: Any, llm_request: Any) -> None:
        if _called_a_tool_this_turn(callback_context):
            return None
        allowed = sorted(wanted & set(llm_request.tools_dict))
        if not allowed:
            return None
        config = llm_request.config or types.GenerateContentConfig()
        forced = types.ToolConfig(
            function_calling_config=types.FunctionCallingConfig(
                mode=types.FunctionCallingConfigMode.ANY, allowed_function_names=allowed
            )
        )
        # ADK hands the callback the request to adjust; the config itself is
        # replaced with a copy rather than edited in place.
        llm_request.config = config.model_copy(update={"tool_config": forced})
        return None

    read_first.read_first = True  # lets tests see which callback is wired
    return read_first
