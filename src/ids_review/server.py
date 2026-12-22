"""The MCP server: Claude's tools for reviewing the models.

The tools are in `tools`; this server registers each of them for one project (the default one: the models folder,
or IDS_REVIEW_HOME). Models are opened once and kept open in this process. The deterministic checks live in
`checks` and `federation`; Claude's judgement is written back with `record_issue` and shown by `build_report`.

    uv run ids-review-mcp        # stdio, for Claude Code / Claude Desktop
"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable

from mcp.server.mcpserver import MCPServer

from . import criteria
from .models import Project, default
from .tools import TOOLS

INSTRUCTIONS = criteria.instructions()


def bound(f: Callable, project: Callable[[], Project]) -> Callable:
    """`f` with its `project` argument filled in and left out of the signature the MCP SDK reads."""
    sig = inspect.signature(f, eval_str=True)

    @functools.wraps(f)
    def call(*args, **kwargs):
        return f(*args, **kwargs, project=project())

    call.__signature__ = sig.replace(parameters=[p for p in sig.parameters.values() if p.name != "project"])
    del call.__wrapped__
    return call


def server(project: Callable[[], Project] = default) -> MCPServer:
    s = MCPServer("ids-review", instructions=INSTRUCTIONS)
    for name, f in TOOLS.items():
        s.tool(name=name)(bound(f, project))
    return s


mcp = server()


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
