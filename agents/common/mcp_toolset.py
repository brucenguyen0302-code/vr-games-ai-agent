"""One place that builds the MCP toolset every agent uses.

Each agent starts mcp_server/server.py as its own subprocess over stdio.
Two things about that subprocess bit us:

1. command="python" ran whatever Python came first on PATH, which may not
   have the mcp package. It must be the agent's own interpreter.
2. The mcp library passes the subprocess only a short allowlist of env
   vars (PATH, HOME, ...). Everything the server reads from the
   environment was lost: VENUE_DB_PATH (so the owner tab and the tools used
   different databases), HF_TOKEN and the Instagram credentials (Hugging
   Face Spaces sets secrets as env vars, not a .env file) and the limits.

The server gets the default allowlist plus exactly the variables it reads.
Nothing else: the model API key stays with the agent process.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters
from mcp.client.stdio import get_default_environment

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
MCP_SERVER_PATH = PROJECT_ROOT / "mcp_server" / "server.py"

# Every variable mcp_server/server.py reads with os.environ. Keep in step
# with the server: tests/test_mcp_launch.py checks this list against it.
SERVER_ENV_VARS = (
    "VENUE_DB_PATH",
    "HF_TOKEN",
    "IG_USER_ID",
    "IG_ACCESS_TOKEN",
    "RATE_LIMIT_GENERATE_IMAGE_PER_HOUR",
    "RATE_LIMIT_REPLY_DM_PER_HOUR",
    "RATE_LIMIT_PUBLISH_PER_HOUR",
    "DM_DRAFTS_PENDING_PER_THREAD",
    "DM_DRAFTS_PENDING_MAX",
)


def server_env() -> dict[str, str]:
    """The environment for the MCP server subprocess, read at call time."""
    env = get_default_environment()
    env.update({key: os.environ[key] for key in SERVER_ENV_VARS if key in os.environ})
    return env


def create_mcp_toolset(tool_filter: list[str]) -> McpToolset:
    """A new stdio connection to the MCP server, limited to `tool_filter`."""
    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable,  # same interpreter (and packages) as the agent
                args=[str(MCP_SERVER_PATH)],
                env=server_env(),
            ),
            timeout=120.0,
        ),
        tool_filter=tool_filter,
    )
