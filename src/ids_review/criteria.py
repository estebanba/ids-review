"""What a review checks, in one place: the IDS's requirements, the checks beyond it, and the reviewer's method.

Three kinds, kept apart because they are different things:
- `specifications`: what the IDS requires, read from the file (no model needed).
- `CHECKS`: deterministic checks beyond the IDS: how good its passes are, and what no IDS can ask (several files). Like the IDS, they produce evidence, not judgement.
- `METHOD`: how the reviewer (an agent, or a person) turns the evidence into issues. This is judgement, and the MCP
  server's instructions are written from it, so what an app shows and what the agent is told are the same text.
"""

from __future__ import annotations

from pathlib import Path

from ifctester import ids

from .checks import PLACEHOLDERS, facet_label
from .federation import KINDS, TOLERANCE_M
from .models import IDS_FILE, REFERENCE, Project


def _value(facet) -> str | None:
    """A facet's required value, when the IDS names one: a simple value, or a restriction written out."""
    v = getattr(facet, "value", None)
    if v is None:
        return None
    return v if isinstance(v, str) else str(v)


def specifications(ids_file: Path | str = IDS_FILE) -> dict:
    """The IDS's specifications as written: what each applies to, what it requires, why, and how to fix it."""
    doc = ids.open(str(ids_file))
    specs = []
    for s in doc.specifications:
        specs.append(
            {
                "name": s.name,
                "description": s.description or "",
                "instructions": s.instructions or "",
                "ifc_version": " ".join(s.ifcVersion) if isinstance(s.ifcVersion, list) else (s.ifcVersion or ""),
                "applies_to": [facet_label(f) for f in s.applicability],
                "requirements": [
                    {
                        "requirement": facet_label(r),
                        "value": _value(r),
                        "data_type": getattr(r, "dataType", None) or None,
                        "optional": getattr(r, "cardinality", "required") == "optional",
                        "instructions": getattr(r, "instructions", None) or "",
                    }
                    for r in s.requirements
                ],
            }
        )
    info = doc.info or {}
    return {"file": Path(ids_file).name, "title": info.get("title", ""), "description": info.get("description", ""), "specifications": specs}


_placeholders = ", ".join(f"“{p}”" for p in sorted(PLACEHOLDERS - {""}))

CHECKS = [
    {
        "key": "hollow",
        "title": "Values that pass the IDS but say nothing",
        "tool": "hollow_passes",
        "what": "Every requirement that passed is profiled: the property's own name as its value, placeholders "
        f"({_placeholders}), one value on every element (10 or more), and classification references without a code.",
        "why": "An IDS can ask for a list of values, a pattern or a range, but a rule that only asks for a value also passes "
        "the parameter's name exported as its value. And a value the rule allows can still be a default nobody chose.",
    },
    {
        "key": "profile",
        "title": "The same property across models",
        "tool": "value_profile",
        "what": "The distinct values of one property over a class in one model, with counts, so two models can be "
        "compared (load-bearing walls in architecture and in structure, for example).",
        "why": "Each model can pass on its own while the two disagree.",
    },
    {
        "key": "storeys",
        "title": "Storeys",
        "tool": "compare_storeys",
        "what": f"Every level in any model, in metres, with each model's storey name at that level (levels within "
        f"{TOLERANCE_M * 100:g} cm are the same).",
        "why": "IDS validates one file at a time; it can't see that two models name or place a storey differently.",
    },
    {
        "key": "georeference",
        "title": "Units and site",
        "tool": "compare_georeference",
        "what": f"Per model: length unit, site latitude and longitude, distance from the {REFERENCE} site, site "
        "origin and true north.",
        "why": "Models in different units or places don't overlay when they are federated.",
    },
    {
        "key": "spaces",
        "title": "Rooms",
        "tool": "compare_spaces",
        "what": f"Each model's spaces matched to the {REFERENCE} model by room number, each difference classed: "
        + "; ".join(f"{k.replace('_', ' ')} ({v})" for k, v in KINDS.items())
        + ".",
        "why": "Disciplines refer to rooms by number; a room that differs between models is a coordination question.",
    },
]

METHOD = [
    {
        "title": "Requirements first",
        "text": "list_models, then run_ids for each model: the deterministic requirements. File names and export times "
        "show which models come from one authoring model (e.g. two Project_MEP_ files exported minutes apart): "
        "address their issues to the one team that owns that model.",
    },
    {
        "title": "A failure may be a wrong class",
        "text": "When a requirement fails, ask whether the failure is a symptom of a wrong IFC class (e.g. accessories "
        "exported as flow terminals) before calling it missing data. ids_failures lists the failing elements.",
    },
    {
        "title": "Question the passes",
        "text": "hollow_passes: requirements that passed IDS whose values are empty, placeholders or suspiciously uniform. "
        "Use value_profile to compare the same property across models (e.g. load-bearing walls in architecture vs "
        "structure). For each, say why the IDS passed it (`accepts` is what the rule allows), why it is still suspect, and "
        "the tighter IDS rule that would catch it (a list of values, a pattern, a range), or that no rule can: a value "
        "the rule allows, left on every element, is a question for the team.",
    },
    {
        "title": "Same building",
        "text": "compare_storeys, compare_georeference, compare_spaces: whether the models describe the same building. "
        f"{REFERENCE} is the reference model.",
    },
    {
        "title": "Judge",
        "text": "Which differences matter, which share a cause, who has to act. Spelling differences in room names are "
        "minor; a storey named differently or a site in another place blocks federation.",
    },
    {
        "title": "Record",
        "text": "record_issue once per thing a team has to fix or decide, with the evidence (counts, examples, GlobalIds) "
        "and the elements it is about, as narrowly as the evidence allows: a specification's failed or passed "
        "elements, the storeys or rooms concerned, GlobalIds, a class, or the whole model. One issue per cause, not "
        "per element; check list_issues before recording one you may have recorded already. Then build_report.",
    },
]

RULES = "Don't invent facts the tools didn't return; check dates and names against them. Say when something is a judgement."


def instructions(project: Project | None = None) -> str:
    """The MCP server's instructions, written from METHOD, with what is particular to the project."""
    head = (
        "You review IFC discipline models before they are federated: a design team checking its own models\n"
        "before release, or a coordinator receiving them. Work in this order:"
    )
    steps = "\n".join(f"{i}. {m['text']}" for i, m in enumerate(METHOD, 1))
    if project and project.models and project.reference != REFERENCE:
        steps = steps.replace(f"{REFERENCE} is the reference model.", f"{project.reference} is the reference model.")
    no_ids = (
        "\nThis delivery has no IDS: run_ids, ids_failures and hollow_passes have nothing to check. Start with the "
        "comparison of the models, and use value_profile for the properties that matter."
    )
    return f"{head}\n{steps}\n{RULES}{no_ids if project and project.models and project.ids_file is None else ''}"


def everything(ids_file: Path | str = IDS_FILE) -> dict:
    """All three, for an app to show."""
    return {"ids": specifications(ids_file), "checks": CHECKS, "method": METHOD, "rules": RULES}
