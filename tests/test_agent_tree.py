"""Four agents: the orchestrator routes, three specialists do the work.

content_agent and publishing_agent used to hand image and video work to
sub-agents (image_agent, video_agent and their publishing_ copies), which
only added a tool each. Those tools now sit on the specialists themselves.
sales_agent and publishing_agent stay apart, so the agent that talks to
customers still has no publish tool.
"""

from agents.content_agent import agent as content
from agents.orchestrator.agent import create_orchestrator_agent
from agents.publishing_agent import agent as publishing
from agents.sales_agent.agent import create_sales_agent

_IMAGE_AND_VIDEO = {"generate_image", "generate_video_script"}
_PUBLISH = {"publish_instagram_post", "publish_tiktok_post", "schedule_post"}


def _tools(agent) -> set[str]:
    return {name for toolset in agent.tools for name in toolset.tool_filter}


def _names(agent) -> list[str]:
    return [agent.name] + [n for sub in agent.sub_agents for n in _names(sub)]


def test_the_tree_has_four_agents() -> None:
    root = create_orchestrator_agent()
    assert sorted(_names(root)) == ["content_agent", "orchestrator", "publishing_agent", "sales_agent"]


def test_content_agent_makes_images_and_scripts_itself() -> None:
    agent = content.create_content_agent()
    assert agent.sub_agents == []
    assert _IMAGE_AND_VIDEO | {"get_brand_guidelines", "get_attractions", "moderate_content"} <= _tools(agent)
    assert not _tools(agent) & _PUBLISH


def test_publishing_agent_makes_images_and_scripts_itself() -> None:
    agent = publishing.create_publishing_agent()
    assert agent.sub_agents == []
    assert _IMAGE_AND_VIDEO <= _tools(agent)


def test_prompts_no_longer_transfer_to_the_old_sub_agents() -> None:
    for prompt in (content.CONTENT_AGENT_INSTRUCTION, publishing.PUBLISHING_AGENT_INSTRUCTION):
        assert "image_agent" not in prompt and "video_agent" not in prompt


def test_the_customer_facing_agent_still_cannot_publish() -> None:
    assert not _tools(create_sales_agent()) & (_PUBLISH | _IMAGE_AND_VIDEO)
