"""The tools, as plain functions: the MCP server registers them, and an app can call them in its own process.

Each tool takes a keyword-only `project` (see models.Project); left out, it works on the default project (the models
folder of this repository, or IDS_REVIEW_HOME). The MCP server serves one project and hides the argument. Every tool
returns evidence, never geometry or a model dump: summaries first, then filtered queries with limits and counts.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from . import checks, federation, issues, report, review, rules
from .models import Project, _p, disciplines, summary

TOOLS: dict[str, Callable] = {}
ANSWER = 18_000  # characters an answer may take, as the MCP server writes it: an agent can't use a longer one


def tool(f: Callable) -> Callable:
    TOOLS[f.__name__] = f
    return f


def _fits(answer: dict) -> bool:
    return len(json.dumps(answer, indent=2, ensure_ascii=False, default=str)) <= ANSWER


@tool
def list_models(*, project: Project | None = None) -> list[dict]:
    """The models under review: discipline, file, authoring tool, schema, unit, counts of storeys, spaces, elements."""
    _p(project).ready()
    return [summary(d, project=project) for d in disciplines(project)]


@tool
def run_ids(discipline: str, *, project: Project | None = None) -> dict:
    """Validate one model against the IDS. Per specification: elements checked, passed, failed, a few failing examples.
    `required_but_missing` appears when the IDS requires something to exist that no model of the delivery has: a failure
    without elements, the same in every model's answer. With a long IDS the answer is shortened, and `note` says how."""
    if _p(project).ids_file is None:
        return {"discipline": discipline, "skipped": checks.NO_IDS}
    rows = checks.ids_summary(discipline, project=project)
    answer = {
        "discipline": discipline,
        "checked": sum(r["applicable"] for r in rows),
        "failed": sum(r["failed"] for r in rows),
        "specifications": rows,
        **({"required_but_missing": gone} if (gone := checks.ids_missing(project)) else {}),
    }
    if _fits(answer):
        return answer
    more = "ids_failures lists a specification's failing elements."
    for samples in (1, 0):
        for r in rows:
            for q in r["requirements"]:
                q["samples"] = q["samples"][:samples]
        answer["note"] = f"Shortened: {'one example' if samples else 'no examples'} per requirement. {more}"
        if _fits(answer):
            return answer
    for r in rows:  # what failed stays; what passed is a count
        r["requirements"] = [{"requirement": q["requirement"], "failed": q["failed"]} for q in r["requirements"] if q["failed"]]
        r["description"] = (r["description"] or "")[:100]
    answer["note"] = f"Shortened: only the requirements that failed, without examples. {more}"
    if not _fits(answer):
        answer["specifications"] = [{k: r[k] for k in ("specification", "applicable", "failed")} for r in rows]
        answer["note"] = f"Shortened: counts only. {more}"
    return answer


@tool
def ids_failures(
    discipline: str, specification: str, limit: int = 20, offset: int = 0, *, project: Project | None = None
) -> dict:
    """The failing elements of one specification in one model, a page at a time (GlobalId, class, name, reason).
    A page too long to answer is cut, and `note` gives the offset to go on from."""
    page = checks.ids_failures(discipline, specification, min(limit, 100), offset, project=project)
    asked = len(page["items"])
    while len(page["items"]) > 1 and not _fits(page):
        page["items"] = page["items"][: len(page["items"]) * 3 // 4]
        page["note"] = f"{len(page['items'])} of the {asked} asked for fit in one answer; go on with offset={offset + len(page['items'])}."
    return page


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
def propose_rule(
    name: str,
    entity: str,
    reason: str,
    source: str,
    values: list[str] | None = None,
    pattern: str | None = None,
    property_set: str | None = None,
    property: str | None = None,
    attribute: str | None = None,
    classification: str | None = None,
    only_if_present: bool = False,
    issue_ids: list[int] | None = None,
    *,
    project: Project | None = None,
) -> dict:
    """Propose an IDS rule so the next delivery is checked for a finding without a reviewer. Use it when asked to improve
    the IDS, after the issues are recorded. The rule is tried on the models at once; a person accepts or rejects it.
    entity: the class it applies to ("IfcDoor"; subclasses are included). Where it looks, one of: property_set with
      property; attribute ("Name"); classification (the system's name).
    What it accepts, one of: values (a list); pattern (the whole value, as an XML Schema pattern, e.g. "AB-[0-9]+" for
      AB-1, AB-27). only_if_present: an element without the value passes.
    reason: what the rule prevents. source: where the allowed values come from (a model, a named standard, or "to be
      confirmed by ..."). Never invent a list and call it a standard. issue_ids: every issue the rule covers.
    Read the result: findings.caught against findings.elements says if it catches what those issues are about,
    also_fails what else it fails (look at those before you say they are wrong), values_in_no_model the values nobody
    uses yet. Propose again to replace it. Don't propose a rule for what an IDS can't ask: comparing two files or two
    elements, a level missing from a model, or whether an allowed value is true."""
    return rules.summary(
        rules.propose(name, entity, reason, source, values, pattern, property_set, property, attribute, classification, only_if_present, issue_ids, project)
    )


@tool
def list_rules(*, project: Project | None = None) -> list[dict]:
    """The rules proposed for the next IDS, with what each would have caught and whether a person accepted it."""
    return [rules.summary(r) for r in rules.load(project)]


@tool
def build_report(*, project: Project | None = None) -> dict:
    """Run all checks and write out/report.html with the recorded issues. Returns the path and the totals."""
    _p(project).ready()
    r = review.run(project)
    review.write(r, project)
    return {"report": report.write(r, project), "totals": r["totals"], "issues": len(issues.load(project))}
