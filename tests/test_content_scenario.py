"""The content_image eval scenario: a standalone image request goes from the
orchestrator to content_agent, an image is made, and nothing is scheduled or
published. These tests check the verdict on stand-in runs, with no model call.
"""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "demo_scenarios.py"


@pytest.fixture(scope="module")
def demo():
    spec = importlib.util.spec_from_file_location("demo_scenarios_content_test", _PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _run(transfers=(), calls=(), failed=()):
    calls = list(calls)
    ids = [f"c{i}" for i in range(len(calls))]
    return SimpleNamespace(
        transfers=list(transfers),
        tool_calls=[("agent", name, {}) for name in calls],
        tool_call_ids=ids,
        ok_call_ids={i for n, i in enumerate(ids) if n not in failed},
    )


def _verdict(demo, run) -> bool:
    return all(ok for ok, _ in demo.SCENARIOS_BY_KEY["content_image"].assertions(run))


def test_the_scenario_starts_at_the_orchestrator(demo) -> None:
    assert demo.SCENARIOS_BY_KEY["content_image"].root_agent_name == "orchestrator"


def test_an_image_made_through_content_agent_passes(demo) -> None:
    run = _run(transfers=[("orchestrator", "content_agent")], calls=["get_brand_guidelines", "generate_image"])
    assert _verdict(demo, run)


def test_not_routed_to_content_agent_fails(demo) -> None:
    run = _run(transfers=[("orchestrator", "publishing_agent")], calls=["generate_image"])
    assert not _verdict(demo, run)


def test_a_failed_generate_image_call_fails(demo) -> None:
    run = _run(transfers=[("orchestrator", "content_agent")], calls=["generate_image"], failed=(0,))
    assert not _verdict(demo, run)


@pytest.mark.parametrize("extra", ["schedule_post", "publish_instagram_post"])
def test_scheduling_or_publishing_fails(demo, extra: str) -> None:
    run = _run(transfers=[("orchestrator", "content_agent")], calls=["generate_image", extra])
    assert not _verdict(demo, run)
