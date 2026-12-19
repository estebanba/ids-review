"""The MCP server: Claude's tools for reviewing the models.

Every tool returns evidence, never geometry or a model dump: summaries first, then filtered queries with limits and
counts. Models are opened once and kept open in this process. The deterministic checks live in `checks` and
`federation`; Claude's judgement is written back with `record_issue` and shown by `build_report`.

    uv run ids-review-mcp        # stdio, for Claude Code / Claude Desktop
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import checks, federation, issues, report, review
from .models import REFERENCE, disciplines, summary

INSTRUCTIONS = f"""You review IFC discipline models for a coordinator. Work in this order:
1. list_models, then run_ids for each model: the deterministic requirements.
2. hollow_passes: requirements that passed IDS but whose values are empty, placeholders or suspiciously uniform.
   Use value_profile to compare the same property across models (e.g. load-bearing walls in architecture vs structure).
3. compare_storeys, compare_georeference, compare_spaces: whether the models describe the same building.
   {REFERENCE} is the reference model.
4. Judge: which differences matter, which share a cause, who has to act. Spelling differences in room names are
   minor; a storey named differently or a site in another place blocks federation.
5. record_issue once per thing a consultant has to fix or decide, with the evidence (counts, examples, GlobalIds).
   One issue per cause, not per element. Then build_report.
Don't invent facts the tools didn't return. Say when something is a judgement."""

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
def record_issue(consultant: str, title: str, detail: str, evidence: str, severity: str = "major", models: list[str] | None = None) -> dict:
    """Write one issue for the consultant who has to act (e.g. "Architect", "MEP engineer", "Structural engineer").
    severity: blocker (prevents federation), major (fix before the next exchange), minor (clean up).
    detail: what is wrong and what to do. evidence: the counts and examples from the tools."""
    return issues.record(consultant, title, detail, evidence, severity, models)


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
