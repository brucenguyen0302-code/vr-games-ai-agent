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
