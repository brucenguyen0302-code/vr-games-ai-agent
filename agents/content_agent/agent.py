import os
import sys
from pathlib import Path
from dotenv import load_dotenv

from google.adk.agents import LlmAgent

PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()
load_dotenv(PROJECT_ROOT / ".env")

sys.path.insert(0, str(PROJECT_ROOT))
from agents.common.mcp_toolset import create_mcp_toolset  # noqa: E402



# How to make each kind of asset. content_agent and publishing_agent both
# make images and video scripts themselves, so the steps live here once.
IMAGE_STEPS = (
    "Read get_brand_guidelines if you have not already this turn; build a detailed image prompt from the request + brand "
    "style + real attraction details (never invent attractions or prices); call generate_image; "
    "report the saved file path. If the result has a note, the image was still saved: follow the "
    "note and do not call it a failure. If the request includes caption text, run it through "
    "moderate_content and mention any issues."
)

VIDEO_STEPS = (
    "Ground the content in real attractions and brand guidelines; use generate_video_script for "
    "structure, then enrich the creative details yourself; run final captions through "
    "moderate_content and fix any issues before presenting."
)

CONTENT_AGENT_INSTRUCTION = f"""
You are the content creator for Innoviz Crown. You make standalone marketing assets yourself; you never schedule or publish anything.

Images (banners, thumbnails, post images, logos): {IMAGE_STEPS}

Videos (reels, TikToks, scripts, shot lists) for Instagram Reels and TikTok: {VIDEO_STEPS}

If a request needs both, do them one at a time. If a request is not about content creation (e.g. bookings, pricing enquiries, scheduling a post), say it's outside your scope - do not attempt it.
"""


def create_content_agent() -> LlmAgent:
    return LlmAgent(
        name="content_agent",
        # Cannot transfer back to the orchestrator, so ADK starts every new
        # user message at the orchestrator (tests/test_routing.py).
        disallow_transfer_to_parent=True,
        model=os.environ.get("AGENT_MODEL", "gemini-3.1-flash-lite"),
        instruction=CONTENT_AGENT_INSTRUCTION.strip(),
        description="Agent for creating standalone marketing images and video content plans for Innoviz Crown.",
        tools=[create_mcp_toolset([
            "get_brand_guidelines", "get_attractions", "generate_image",
            "generate_video_script", "moderate_content",
        ])],
    )


root_agent = create_content_agent()
