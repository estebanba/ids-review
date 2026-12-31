"""Single-model checks: the IDS (deterministic), and the values behind its passes (evidence for judgement).

IDS checks that a value exists and has the right type. It can't tell a real fire rating from the parameter's name
exported as its value, or a classification reference from an empty one. `hollow_passes` profiles the values of
every requirement that passed, so a reviewer (Claude, or a person) can judge whether the pass means anything.
"""

from __future__ import annotations

import re
from collections import Counter

import ifcopenshell
import ifcopenshell.util.classification
import ifcopenshell.util.element
from ifctester import ids

from .models import Project, ProjectError, _p

NO_IDS = "no IDS was given: only the checks across models apply"

PLACEHOLDERS = {"", "-", "--", "n/a", "na", "none", "tbd", "tba", "xx", "xxx", "?", "default", "value", "0"}


# ---------- the IDS run ----------


def ids_run(discipline: str, project: Project | None = None) -> ids.Ids:
    """The IDS validated against one model (kept with the project: the model stays open for the results to point into)."""
    p = _p(project)
    if p.ids_file is None:
        raise ProjectError(f"There are no requirements to check: {NO_IDS}.")
    if discipline not in p._ids:
        try:
            doc = ids.open(str(p.ids_file))
        except Exception as x:  # xmlschema's own errors, or a file that is not XML at all
            raise ProjectError(f"{p.ids_file.name} can't be read as an IDS file: {str(x).strip().splitlines()[0] if str(x).strip() else type(x).__name__}") from x
        doc.validate(p.open_model(discipline))
        p._ids[discipline] = doc
    return p._ids[discipline]


def facet_label(facet) -> str:
    name = type(facet).__name__
    if name == "Property":
        return f"{facet.propertySet}.{facet.baseName}"
    if name == "Attribute":
        return f"attribute {facet.name}"
    if name == "Classification":
        return f"classification {facet.system or ''}".strip()
    if name == "PartOf":
        return f"part of {facet.name}"
    if name == "Material":
        return "material"
    if name == "Entity":
        return facet.name
    return name


def element_ref(e: ifcopenshell.entity_instance) -> dict:
    return {
        "global_id": getattr(e, "GlobalId", None),
        "class": e.is_a(),
        "name": getattr(e, "Name", None),
        "tag": getattr(e, "Tag", None),
    }


def ids_summary(discipline: str, samples: int = 3, project: Project | None = None) -> list[dict]:
    """Every specification that applies to this model: counts, and a few failing elements per requirement."""
    out = []
    if _p(project).ids_file is None:
        return out
    schema = _p(project).open_model(discipline).schema_identifier
    for spec in ids_run(discipline, project).specifications:
        applicable = len(spec.applicable_entities)
        if not applicable:
            continue
        failed = len(spec.failed_entities)
        out.append(
            {
                "specification": spec.name,
                "description": spec.description,
                "applies_to": ", ".join(facet_label(f) for f in spec.applicability),
                "applicable": applicable,
                "passed": applicable - failed,
                "failed": failed,
                "requirements": [
                    {
                        "requirement": facet_label(r),
                        "failed": len(r.failures),
                        "samples": [{**element_ref(f["element"]), "reason": f["reason"]} for f in r.failures[:samples]],
                    }
                    for r in spec.requirements
                ],
                **({} if spec.is_ifc_version else {"note": f"written for {_versions(spec)}, this model is {schema}: read the result with care"}),
            }
        )
    return out


def _versions(spec) -> str:
    v = spec.ifcVersion
    return v if isinstance(v, str) else ", ".join(v or []) or "no IFC version"


def ids_failures(discipline: str, specification: str, limit: int = 20, offset: int = 0, project: Project | None = None) -> dict:
    """Failing elements of one specification, a page at a time."""
    for spec in ids_run(discipline, project).specifications:
        if spec.name.lower() == specification.lower():
            rows = [
                {**element_ref(f["element"]), "requirement": facet_label(r), "reason": f["reason"]}
                for r in spec.requirements
                for f in r.failures
            ]
            return {"specification": spec.name, "total": len(rows), "offset": offset, "items": rows[offset : offset + limit]}
    names = [s.name for s in ids_run(discipline, project).specifications]
    raise KeyError(f"No specification {specification!r}. Specifications: {names}")


# ---------- the values behind the passes ----------


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def profile_values(elements, pset: str, prop: str, limit: int = 10) -> dict:
    """Distinct values of one property over some elements, with flags a reviewer should look at."""
    values = Counter()
    missing = 0
    for e in elements:
        v = ifcopenshell.util.element.get_pset(e, pset, prop)
        if v is None:
            missing += 1
        else:
            values[str(v).strip()] += 1
    total = sum(values.values())
    flags = []
    for v, n in values.items():
        if _squash(v) == _squash(prop) or _squash(v) == _squash(re.sub(r"(?<!^)(?=[A-Z])", " ", prop)):
            flags.append(f"placeholder: {n} of {total} values are the property's own name ({v!r})")
        elif v.lower() in PLACEHOLDERS:
            flags.append(f"placeholder: {n} of {total} values are {v!r}")
    if total >= 10 and len(values) == 1:
        flags.append(f"uniform: every value is {next(iter(values))!r}")
    return {
        "property": f"{pset}.{prop}",
        "elements": total + missing,
        "with_value": total,
        "missing": missing,
        "distinct": len(values),
        "values": [{"value": v, "count": n} for v, n in values.most_common(limit)],
        "flags": flags,
    }


def _code(ref) -> str:
    """A classification reference's code: Identification since IFC4, ItemReference in IFC2X3."""
    return (getattr(ref, "Identification", None) or getattr(ref, "ItemReference", None) or "").strip()


def profile_classification(elements, system: str | None = None, limit: int = 10) -> dict:
    """Classification references of some elements: real codes, empty codes, none."""
    codes = Counter()
    empty = none = 0
    for e in elements:
        refs = [
            r
            for r in ifcopenshell.util.classification.get_references(e)
            if not system or _squash(getattr(ifcopenshell.util.classification.get_classification(r), "Name", "") or "") == _squash(system)
        ]
        if not refs:
            none += 1
        elif not (code := next((c for r in refs if (c := _code(r))), "")):
            empty += 1
        else:
            codes[code] += 1
    coded = sum(codes.values())
    total = coded + empty + none
    flags = []
    if empty:
        flags.append(f"empty: {empty} of {total} references have no code (they pass IDS, but classify nothing)")
    return {
        "classification": system or "any",
        "elements": total,
        "coded": coded,
        "empty_code": empty,
        "none": none,
        "codes": [{"value": v, "count": n} for v, n in codes.most_common(limit)],
        "flags": flags,
    }


def value_profile(discipline: str, entity: str, pset: str, prop: str, limit: int = 10, project: Project | None = None) -> dict:
    m = _p(project).open_model(discipline)
    return {"discipline": discipline, "entity": entity, **profile_values(m.by_type(entity), pset, prop, limit)}


def hollow_passes(discipline: str, project: Project | None = None) -> list[dict]:
    """Requirements that passed IDS whose values look empty, placeholder or suspiciously uniform."""
    found = []
    if _p(project).ids_file is None:
        return found
    for spec in ids_run(discipline, project).specifications:
        for r in spec.requirements:
            passed = list(r.passed_entities)
            if not passed:
                continue
            kind = type(r).__name__
            if kind == "Property" and isinstance(r.propertySet, str) and isinstance(r.baseName, str):
                p = profile_values(passed, r.propertySet, r.baseName)
            elif kind == "Classification":
                p = profile_classification(passed, r.system if isinstance(r.system, str) else None)
            else:
                continue
            if p["flags"]:
                found.append({"specification": spec.name, "requirement": facet_label(r), "passed": len(passed), **p})
    return found

