"""Smoke test over the real protocol: start the MCP server on stdio, call every read tool, check answers and sizes.

    uv run python scripts/smoke_mcp.py

Fails if a tool errors or answers with more than MAX_CHARS characters: tools return evidence, never a model dump
(a 100k-character answer is unusable for an agent).
"""

from __future__ import annotations

import asyncio
import json
import sys
import time

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

MAX_CHARS = 20_000
CALLS = [
    ("list_models", {}),
    ("run_ids", {"discipline": "Architectural"}),
    ("run_ids", {"discipline": "Structural"}),
    ("ids_failures", {"discipline": "Structural", "specification": "Beams have a material", "limit": 5}),
    ("hollow_passes", {}),
    ("value_profile", {"discipline": "Structural", "entity": "IfcWallStandardCase", "property_set": "Pset_WallCommon", "property": "LoadBearing"}),
    ("compare_storeys", {}),
    ("compare_georeference", {}),
    ("compare_spaces", {"discipline": "HVAC", "kinds": ["different_name", "renumbered"]}),
    ("list_issues", {}),
]


def text_of(result) -> str:
    return "".join(getattr(c, "text", "") for c in result.content)


async def main() -> int:
    params = StdioServerParameters(command="uv", args=["run", "ids-review-mcp"])
    failures = 0
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            tools = await session.list_tools()
            print(f"server {init.server_info.name}: {len(tools.tools)} tools")
            for name, args in CALLS:
                t = time.time()
                result = await session.call_tool(name, args)
                body = text_of(result)
                ok = not result.is_error and len(body) <= MAX_CHARS
                failures += not ok
                print(f"{'ok  ' if ok else 'FAIL'} {name:22} {len(body):>7,} chars {time.time() - t:5.2f}s  {json.dumps(args)[:60]}")
                if result.is_error:
                    print("     ", body[:300])
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
