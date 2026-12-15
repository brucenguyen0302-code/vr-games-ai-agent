import os
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from dotenv import load_dotenv

from google.adk.agents import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext

try:
    from common.read_first import make_read_first
except ImportError:
    from agents.common.read_first import make_read_first

try:
    from sales_agent.agent import create_sales_agent
except ImportError:
    from agents.sales_agent.agent import create_sales_agent

try:
    from content_agent.agent import create_content_agent
except ImportError:
    from agents.content_agent.agent import create_content_agent

try:
    from publishing_agent.agent import create_publishing_agent
except ImportError:
    from agents.publishing_agent.agent import create_publishing_agent

PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
load_dotenv(PROJECT_ROOT / ".env")

ORCHESTRATOR_INSTRUCTION = """
You are the coordinator for Innoviz Crown's business automation system. You route requests to the right specialist and never do the work yourself.

Routing: to hand off a request, call the transfer_to_agent tool with the argument set to the specialist's name. Do not attempt to call a specialist directly by name - they are agents, not tools; transfer_to_agent is the only way to hand off work.
- Customer questions, bookings, pricing, availability, DMs, complaints → call transfer_to_agent with the argument sales_agent.
- Standalone creative assets (an image, a video script) with no publishing involved → call transfer_to_agent with the argument content_agent.
- Anything about posting, scheduling, campaigns, or approvals → call transfer_to_agent with the argument publishing_agent.

Every new user message comes to you first, even in the middle of a conversation with a specialist. Read the conversation so far: a short reply like "yes, book it" or "check again" continues the specialist that was handling it, so transfer to that same specialist.

If a request spans several specialists (e.g. "make a post about our busiest attraction"), transfer to the specialist that owns the end result (here publishing_agent); specialists pass work to each other directly, and control does not come back to you within the same message.

Never invent business facts yourself - you have no tools; all facts come from specialists.
"""

_VENUE_TZ = ZoneInfo("Australia/Sydney")  # AEST/AEDT, follows daylight saving


def _current_date_line() -> str:
    now = datetime.now(_VENUE_TZ)
    return (
        f"Today is {now.strftime('%Y-%m-%d')} ({now.strftime('%A')}), "
        "Australia/Sydney timezone. Use this to reason about relative dates "
        "when sequencing work across specialists.\n\n"
    )


def build_orchestrator_instruction(context: ReadonlyContext) -> str:
    # Evaluated per-request via ADK's InstructionProvider, so the date is
    # always fresh rather than frozen at module import time.
    return _current_date_line() + ORCHESTRATOR_INSTRUCTION.strip()


def create_orchestrator_agent() -> LlmAgent:
    return LlmAgent(
        name="orchestrator",
        model=os.environ.get("AGENT_MODEL", "gemini-3.1-flash-lite"),
        instruction=build_orchestrator_instruction,
        description="Root coordinator for Innoviz Crown's business automation system.",
        sub_agents=[create_sales_agent(), create_content_agent(), create_publishing_agent()],
        # With no read tools, read-first leaves only transfer_to_agent: the
        # orchestrator must route every message and cannot answer from an
        # earlier turn's memory (agents/common/read_first.py).
        before_model_callback=make_read_first([]),
    )


root_agent = create_orchestrator_agent()
