"""The tools, as plain functions: the MCP server registers them, and an app can call them in its own process.

Each tool takes a keyword-only `project` (see models.Project); left out, it works on the default project (the models
folder of this repository, or IDS_REVIEW_HOME). The MCP server serves one project and hides the argument. Every tool
returns evidence, never geometry or a model dump: summaries first, then filtered queries with limits and counts.
"""

from __future__ import annotations

from collections.abc import Callable

from . import checks, federation, issues, report, review
from .models import Project, _p, disciplines, summary

TOOLS: dict[str, Callable] = {}


def tool(f: Callable) -> Callable:
    TOOLS[f.__name__] = f
    return f


@tool
def list_models(*, project: Project | None = None) -> list[dict]:
    """The models under review: discipline, file, authoring tool, schema, unit, counts of storeys, spaces, elements."""
    _p(project).ready()
    return [summary(d, project=project) for d in disciplines(project)]


@tool
def run_ids(discipline: str, *, project: Project | None = None) -> dict:
    """Validate one model against the IDS. Per specification: elements checked, passed, failed, a few failing examples."""
    if _p(project).ids_file is None:
        return {"discipline": discipline, "skipped": checks.NO_IDS}
    rows = checks.ids_summary(discipline, project=project)
    return {
        "discipline": discipline,
        "checked": sum(r["applicable"] for r in rows),
        "failed": sum(r["failed"] for r in rows),
        "specifications": rows,
    }


@tool
def ids_failures(
    discipline: str, specification: str, limit: int = 20, offset: int = 0, *, project: Project | None = None
) -> dict:
    """The failing elements of one specification in one model, a page at a time (GlobalId, class, name, reason)."""
    return checks.ids_failures(discipline, specification, min(limit, 100), offset, project=project)


@tool
def hollow_passes(discipline: str | None = None, *, project: Project | None = None) -> dict:
    """Requirements that passed IDS whose values look hollow: the property's own name as value, placeholders,
    one value for every element, classification references without a code. One model, or all if none is given."""
    if _p(project).ids_file is None:
        return {"skipped": checks.NO_IDS}
    ds = [discipline] if discipline else disciplines(project)
    return {d: checks.hollow_passes(d, project=project) for d in ds}


@tool
def value_profile(
    discipline: str, entity: str, property_set: str, property: str, limit: int = 10, *, project: Project | None = None
) -> dict:
    """Distinct values of one property over all elements of a class in one model, with counts and flags.
    Example: value_profile("Structural", "IfcWallStandardCase", "Pset_WallCommon", "LoadBearing")."""
    return checks.value_profile(discipline, entity, property_set, property, min(limit, 50), project=project)


@tool
def compare_storeys(*, project: Project | None = None) -> dict:
    """Every level in any model (in metres), with each model's storey name at that level or none."""
    return federation.compare_storeys(project)


@tool
def compare_georeference(*, project: Project | None = None) -> dict:
    """Per model: length unit, site latitude/longitude, distance from the reference site, site origin, true north."""
    return federation.compare_georeference(project)


@tool
def compare_spaces(
    discipline: str, kinds: list[str] | None = None, limit: int = 25, offset: int = 0, *, project: Project | None = None
) -> dict:
    """One model's spaces matched to the reference model by room number. Each difference is classified:
    different_name, renumbered, missing, extra, spelling, punctuation. Filter with kinds; page with limit/offset."""
    return federation.compare_spaces(discipline, None, kinds, min(limit, 100), offset, project=project)


@tool
def record_issue(
    consultant: str,
    title: str,
    detail: str,
    evidence: str,
    severity: str = "major",
    models: list[str] | None = None,
    elements: list[dict] | None = None,
    *,
    project: Project | None = None,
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
    return issues.record(consultant, title, detail, evidence, severity, models, elements, project=project)


@tool
def list_issues(*, project: Project | None = None) -> list[dict]:
    """The issues recorded so far."""
    return issues.load(project)


@tool
def remove_issue(issue_id: int, *, project: Project | None = None) -> bool:
    """Remove one recorded issue by id."""
    return issues.remove(issue_id, project)


@tool
def clear_issues(*, project: Project | None = None) -> int:
    """Remove every recorded issue (to start a review over). Returns how many were removed."""
    return issues.clear(project)


@tool
def build_report(*, project: Project | None = None) -> dict:
    """Run all checks and write out/report.html with the recorded issues. Returns the path and the totals."""
    _p(project).ready()
    r = review.run(project)
    review.write(r, project)
    return {"report": report.write(r, project), "totals": r["totals"], "issues": len(issues.load(project))}
