"""The MCP server: the agent's tools for reviewing the models, with any model and any harness that speaks MCP.

The tools are in `tools`; this server registers each of them for one project (the default one: the models folder,
or IDS_REVIEW_HOME; or the folder given on the command line). Models are opened once and kept open in this process. The deterministic checks live in
`checks` and `federation`; the agent's judgement is written back with `record_issue` and shown by `build_report`.

    uv run ids-review-mcp [folder]        # stdio; the harness starts it
"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import criteria
from .models import Project, default
from .tools import TOOLS

INSTRUCTIONS = criteria.instructions()  # what every review is told; a project adds its own particulars


def bound(f: Callable, project: Callable[[], Project]) -> Callable:
    """`f` with its `project` argument filled in and left out of the signature the MCP SDK reads. What a tool refuses
    reaches the agent with its reason (the SDK passes on only a ToolError's message), so it can correct the call."""
    sig = inspect.signature(f, eval_str=True)

    @functools.wraps(f)
    def call(*args, **kwargs):
        try:
            return f(*args, **kwargs, project=project())
        except (ValueError, KeyError) as x:
            raise ToolError(str(x.args[0]) if x.args else type(x).__name__) from x

    call.__signature__ = sig.replace(parameters=[p for p in sig.parameters.values() if p.name != "project"])
    del call.__wrapped__
    return call


def server(project: Callable[[], Project] = default) -> MCPServer:
    s = MCPServer("ids-review", instructions=criteria.instructions(project()))
    for name, f in TOOLS.items():
        s.tool(name=name)(bound(f, project))
    return s


def main() -> None:
    from .cli import parser, project_of

    p = project_of(parser("ids-review-mcp", "The MCP server for one set of IFC models: an agent's tools for reviewing them.").parse_args())
    server(lambda: p).run("stdio")


if __name__ == "__main__":
    main()
