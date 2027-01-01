"""Smoke test over the real protocol: start the MCP server on stdio, call every read tool, check answers and sizes.
Then record an issue with element selectors (and one with a wrong selector, which must be refused) in a scratch
IDS_REVIEW_HOME, so out/issues.json here is never touched.

    uv run python scripts/smoke_mcp.py

Fails if a tool errors or answers with more than MAX_CHARS characters: tools return evidence, never a model dump
(a 100k-character answer is unusable for an agent).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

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


ROOT = Path(__file__).resolve().parents[1]
WRITES = [
    (
        "record_issue",
        {
            "consultant": "Architect",
            "title": "Smoke: door fire ratings",
            "detail": "test",
            "evidence": "test",
            "elements": [
                {"discipline": "Architectural", "specification": "Doors have a fire rating", "which": "passed"},
                {"discipline": "HVAC"},
            ],
        },
        True,
    ),
    ("record_issue", {"consultant": "x", "title": "bad", "detail": "x", "evidence": "x", "elements": [{"discipline": "Nowhere"}]}, False),
    ("list_issues", {}, True),
    (
        "propose_rule",
        {
            "name": "Smoke: door ratings from a list",
            "entity": "IfcDoor",
            "property_set": "Pset_DoorCommon",
            "property": "FireRating",
            "values": ["F30", "F90"],
            "reason": "test",
            "source": "test",
            "issue_ids": [1],
        },
        True,
    ),
    ("list_rules", {}, True),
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

    # writes, in a scratch home that links the models and the IDS
    with tempfile.TemporaryDirectory() as home:
        for d in ("models", "ids"):
            os.symlink(ROOT / d, Path(home) / d)
        params = StdioServerParameters(command="uv", args=["run", "--directory", str(ROOT), "ids-review-mcp"], env=os.environ | {"IDS_REVIEW_HOME": home})
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                for name, args, should_pass in WRITES:
                    result = await session.call_tool(name, args)
                    body = text_of(result)
                    ok = result.is_error != should_pass and len(body) <= MAX_CHARS
                    if ok and name == "record_issue" and should_pass:
                        counts = [e["count"] for e in json.loads(body)["elements"]]
                        ok = counts == [254, 0]
                    if not should_pass:
                        ok = ok and "Unknown discipline 'Nowhere'" in body  # the agent is told why
                    if ok and name == "propose_rule":
                        ok = json.loads(body)["result"]["findings"] == {"elements": 254, "caught": 254, "also_fails": 0}
                    failures += not ok
                    note = "refused as it should be" if not should_pass and result.is_error else body[:70].replace("\n", " ")
                    print(f"{'ok  ' if ok else 'FAIL'} {name:22} {len(body):>7,} chars        {note}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
