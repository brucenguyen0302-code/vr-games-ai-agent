"""What a public Hugging Face Space needs before it goes up.

1. A password. Without one, anyone with the link can use the owner tab
   (approve posts, send DMs) and spend the Gemini free quota.
2. A cap on model calls per chat turn. ADK's default is 500, so an agent
   stuck in a loop could make hundreds of calls from one message. The
   most any recorded eval run used is 17.
3. The Space config block, ready to paste at the top of the README. It is
   kept in the deploy section, not at the top, so the GitHub page starts
   with the project instead of a config table.
"""

import asyncio
import re
from pathlib import Path

import pytest

import app

PROJECT_ROOT = Path(__file__).resolve().parent.parent


# --- 1. password -----------------------------------------------------------------------


@pytest.fixture
def clean_env(monkeypatch):
    for key in ("APP_USERNAME", "APP_PASSWORD", "SPACE_ID", "AGENT_MAX_LLM_CALLS"):
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


def test_no_password_is_fine_on_your_own_machine(clean_env) -> None:
    assert app.auth_from_env() is None


def test_username_and_password_turn_on_login(clean_env) -> None:
    clean_env.setenv("APP_USERNAME", "owner")
    clean_env.setenv("APP_PASSWORD", "s3cret-test")

    assert app.auth_from_env() == ("owner", "s3cret-test")


def test_a_space_without_a_password_refuses_to_start(clean_env) -> None:
    clean_env.setenv("SPACE_ID", "someone/innoviz-demo")

    with pytest.raises(RuntimeError, match="APP_PASSWORD"):
        app.auth_from_env()


def test_half_a_login_is_a_mistake_not_an_open_app(clean_env) -> None:
    clean_env.setenv("APP_PASSWORD", "s3cret-test")

    with pytest.raises(RuntimeError, match="APP_USERNAME"):
        app.auth_from_env()


# --- 2. model calls per turn ---------------------------------------------------------


def test_model_calls_per_turn_are_capped(clean_env) -> None:
    assert app.run_config().max_llm_calls == 30

    clean_env.setenv("AGENT_MAX_LLM_CALLS", "12")
    assert app.run_config().max_llm_calls == 12


class _FakeRunner:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.kwargs: dict = {}

    async def run_async(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return
        yield  # an async generator, like ADK's


def _chat(monkeypatch, runner: _FakeRunner):
    from google.adk.sessions import InMemorySessionService

    monkeypatch.setattr(app, "GOOGLE_API_KEY", "test-key")
    monkeypatch.setattr(app, "_get_runner", lambda: runner)
    monkeypatch.setattr(app, "_session_service", InMemorySessionService())
    return asyncio.run(app.chat_respond("hi", [], "session-test"))


def test_chat_passes_the_cap_to_the_runner(clean_env, monkeypatch) -> None:
    runner = _FakeRunner()

    _chat(monkeypatch, runner)

    assert runner.kwargs["run_config"].max_llm_calls == 30


def test_hitting_the_cap_gives_a_clear_message(clean_env, monkeypatch) -> None:
    from google.adk.agents.invocation_context import LlmCallsLimitExceededError

    history, *_ = _chat(monkeypatch, _FakeRunner(LlmCallsLimitExceededError("Max number of llm calls limit of 30 exceeded")))

    reply = history[-1]["content"]
    assert "30" in reply and "model calls" in reply


# --- 3. Space config ------------------------------------------------------------------


def _space_config_block(readme: str) -> str:
    deploy = readme.split("### Deploying to Hugging Face Spaces", 1)[1]
    block = re.search(r"```yaml\n\s*---\n(.*?)\n\s*---\n\s*```", deploy, re.S)
    assert block, "the deploy section has no Space config block"
    return block.group(1)


def test_readme_does_not_start_with_the_space_config() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text()
    assert readme.startswith("# ")


def test_deploy_section_has_the_space_config() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text()
    header = _space_config_block(readme)

    assert "sdk: gradio" in header
    assert "app_file: app.py" in header
    gradio_pin = re.search(r"^gradio==(\S+)$", (PROJECT_ROOT / "requirements.txt").read_text(), re.M).group(1)
    assert f"sdk_version: {gradio_pin}" in header
