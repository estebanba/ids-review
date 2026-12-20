"""The MCP server: Claude's tools for reviewing the models.

Every tool returns evidence, never geometry or a model dump: summaries first, then filtered queries with limits and
counts. Models are opened once and kept open in this process. The deterministic checks live in `checks` and
`federation`; Claude's judgement is written back with `record_issue` and shown by `build_report`.

    uv run ids-review-mcp        # stdio, for Claude Code / Claude Desktop
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import checks, criteria, federation, issues, report, review
from .models import REFERENCE, disciplines, summary

INSTRUCTIONS = criteria.instructions()

mcp = MCPServer("ids-review", instructions=INSTRUCTIONS)


@mcp.tool()
def list_models() -> list[dict]:
    """The models under review: discipline, file, authoring tool, schema, unit, counts of storeys, spaces, elements."""
    return [summary(d) for d in disciplines()]


@mcp.tool()
def run_ids(discipline: str) -> dict:
    """Validate one model against the IDS. Per specification: elements checked, passed, failed, a few failing examples."""
    rows = checks.ids_summary(discipline)
    return {
        "discipline": discipline,
        "checked": sum(r["applicable"] for r in rows),
        "failed": sum(r["failed"] for r in rows),
        "specifications": rows,
    }


@mcp.tool()
def ids_failures(discipline: str, specification: str, limit: int = 20, offset: int = 0) -> dict:
    """The failing elements of one specification in one model, a page at a time (GlobalId, class, name, reason)."""
    return checks.ids_failures(discipline, specification, min(limit, 100), offset)


@mcp.tool()
def hollow_passes(discipline: str | None = None) -> dict:
    """Requirements that passed IDS whose values look hollow: the property's own name as value, placeholders,
    one value for every element, classification references without a code. One model, or all if none is given."""
    ds = [discipline] if discipline else disciplines()
    return {d: checks.hollow_passes(d) for d in ds}


@mcp.tool()
def value_profile(discipline: str, entity: str, property_set: str, property: str, limit: int = 10) -> dict:
    """Distinct values of one property over all elements of a class in one model, with counts and flags.
    Example: value_profile("Structural", "IfcWallStandardCase", "Pset_WallCommon", "LoadBearing")."""
    return checks.value_profile(discipline, entity, property_set, property, min(limit, 50))


@mcp.tool()
def compare_storeys() -> dict:
    """Every level in any model (in metres), with each model's storey name at that level or none."""
    return federation.compare_storeys()


@mcp.tool()
def compare_georeference() -> dict:
    """Per model: length unit, site latitude/longitude, distance from the reference site, site origin, true north."""
    return federation.compare_georeference()


@mcp.tool()
def compare_spaces(discipline: str, kinds: list[str] | None = None, limit: int = 25, offset: int = 0) -> dict:
    """One model's spaces matched to the reference model by room number. Each difference is classified:
    different_name, renumbered, missing, extra, spelling, punctuation. Filter with kinds; page with limit/offset."""
    return federation.compare_spaces(discipline, REFERENCE, kinds, min(limit, 100), offset)


@mcp.tool()
def record_issue(
    consultant: str,
    title: str,
    detail: str,
    evidence: str,
    severity: str = "major",
    models: list[str] | None = None,
    elements: list[dict] | None = None,
) -> dict:
    """Write one issue for the team that has to act (e.g. "Architect", "MEP engineer", "Structural engineer").
    severity: blocker (the models can't be released or federated as they are), major (fix before the next exchange),
    minor (clean up). detail: what is wrong and what to do. evidence: the counts and examples from the tools.
    elements: which elements the issue is about, one selector per model, each with "discipline" and one of
      "specification": "<IDS name>" with "which": failed|passed|applicable (and "property": "<Pset.Property>" when
      the specification checks several properties and the issue is about one); "storeys": ["<name>", ...];
      "rooms": ["<number>", ...]; "room_differences": true or a list of compare_spaces kinds;
      "global_ids": [...]; "entity": "IfcDoor" (every element of the class); or only "discipline" for the whole model
      (site, units, true north). Use the narrowest one that fits: the storeys or rooms concerned, not every storey
      or room. The selectors are checked; the answer gives each one's label and element count."""
    return issues.record(consultant, title, detail, evidence, severity, models, elements)


@mcp.tool()
def list_issues() -> list[dict]:
    """The issues recorded so far."""
    return issues.load()


@mcp.tool()
def remove_issue(issue_id: int) -> bool:
    """Remove one recorded issue by id."""
    return issues.remove(issue_id)


@mcp.tool()
def clear_issues() -> int:
    """Remove every recorded issue (to start a review over). Returns how many were removed."""
    return issues.clear()


@mcp.tool()
def build_report() -> dict:
    """Run all checks and write out/report.html with the recorded issues. Returns the path and the totals."""
    r = review.run()
    review.write(r)
    return {"report": report.write(r), "totals": r["totals"], "issues": len(issues.load())}


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
