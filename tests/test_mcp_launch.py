"""The agents start the MCP server as a subprocess. With command="python"
that subprocess used whichever Python came first on PATH, which on a
machine with a conda env (or a deploy image) may not have mcp installed:
the server crashed with "No module named 'mcp'". It must use the same
interpreter the agents run in."""

import sys

import pytest

from agents.content_agent import agent as content
from agents.publishing_agent import agent as publishing
from agents.sales_agent import agent as sales


@pytest.mark.parametrize("module", [sales, publishing, content])
def test_mcp_server_runs_with_the_current_interpreter(module) -> None:
    toolset = module.create_mcp_toolset(["get_pricing"])

    params = toolset._connection_params.server_params
    assert params.command == sys.executable


# --- environment passed to the server ----------------------------------------------
#
# The mcp library starts the server with only a short allowlist of env vars
# (PATH, HOME, ...). VENUE_DB_PATH, HF_TOKEN, the Instagram credentials and
# the limits never reached it: the Gradio owner tab read one database while
# the agent's tools wrote another, and on Hugging Face Spaces (secrets are
# env vars, no .env file) image generation would fall back to the mock.

SERVER_VARS = {
    "VENUE_DB_PATH": "/tmp/somewhere/venue.db",
    "HF_TOKEN": "hf_test_value",
    "IG_USER_ID": "123",
    "RATE_LIMIT_PUBLISH_PER_HOUR": "4",
    "DM_DRAFTS_PENDING_MAX": "9",
}


@pytest.mark.parametrize("module", [sales, publishing, content])
def test_server_gets_the_variables_it_reads(module, monkeypatch) -> None:
    for key, value in SERVER_VARS.items():
        monkeypatch.setenv(key, value)

    env = module.create_mcp_toolset(["get_pricing"])._connection_params.server_params.env

    assert env is not None
    for key, value in SERVER_VARS.items():
        assert env.get(key) == value, key
    assert "PATH" in env


def test_server_does_not_get_what_it_does_not_need(monkeypatch) -> None:
    """Least privilege: the model API key stays with the agent process."""
    monkeypatch.setenv("GOOGLE_API_KEY", "not-for-the-server")

    env = sales.create_mcp_toolset(["get_pricing"])._connection_params.server_params.env

    assert "GOOGLE_API_KEY" not in env


def test_a_real_server_process_writes_to_the_configured_database(venue_db, monkeypatch) -> None:
    """End to end through the stdio transport, the path the agents use: a
    draft saved by the server subprocess lands in VENUE_DB_PATH."""
    import asyncio
    import sqlite3

    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    monkeypatch.setenv("VENUE_DB_PATH", str(venue_db))
    params = sales.create_mcp_toolset(["draft_instagram_dm_reply"])._connection_params.server_params

    async def draft() -> None:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await session.call_tool(
                    "draft_instagram_dm_reply",
                    {"thread_id": "thread_1", "message_text": "Hi! 360 Flight is $25 per person."},
                )

    asyncio.run(asyncio.wait_for(draft(), timeout=60))

    conn = sqlite3.connect(venue_db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM dm_drafts WHERE thread_id = 'thread_1'").fetchone()[0] == 1
    finally:
        conn.close()


def test_env_list_matches_what_the_server_reads() -> None:
    """A variable added to the server but not to SERVER_ENV_VARS would be
    silently dropped again."""
    import re
    from pathlib import Path

    from agents.common.mcp_toolset import SERVER_ENV_VARS

    source = (Path(__file__).resolve().parent.parent / "mcp_server" / "server.py").read_text()
    read = set(re.findall(r'os\.environ(?:\.get\(|\[)"([A-Z0-9_]+)"', source))

    assert read == set(SERVER_ENV_VARS)
