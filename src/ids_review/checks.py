"""Single-model checks: the IDS (deterministic), and the values behind its passes (evidence for judgement).

An IDS checks what it was written to check. It can ask for a list of values, a pattern or a range, but a rule that only
asks for a value also passes the parameter's name exported as its value, and a listed value can still be a default left
on every element. `hollow_passes` profiles the values of every requirement that passed and says what the rule accepts,
so a reviewer (an agent, or a person) can judge whether the pass means anything, or whether the rule is too loose.
"""

from __future__ import annotations

import re
from collections import Counter

import ifcopenshell
import ifcopenshell.util.classification
import ifcopenshell.util.element
from ifctester import ids

from .models import Project, ProjectError, _p

NOT_ALLOWED = "the IDS allows none of these"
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
        m = p.open_model(discipline)
        try:
            doc.validate(m)
        except Exception as x:  # IfcTester stops on a few kinds of data (scripts/check_testcases.py lists the known ones)
            raise ProjectError(f"{p.ids_file.name} can't be checked on {discipline}: IfcTester stopped with {type(x).__name__}: {x}") from x
        for spec in doc.specifications:
            if spec.get_usage() == "prohibited":  # every match is a failure; IfcTester says so only in the status
                spec.failed_entities.update(spec.applicable_entities)
        p._ids[discipline] = doc
    return p._ids[discipline]


def _required_but_empty(spec) -> bool:
    return spec.get_usage() == "required" and not spec.applicable_entities


def ids_missing(project: Project | None = None) -> list[dict]:
    """What the IDS requires to exist and no model has. An IDS serves all disciplines, so "there must be doors" is met
    by any one model: only when none has them has the delivery failed the specification."""
    p = _p(project)
    if p.ids_file is None:
        return []
    out = []
    runs = [ids_run(d, p).specifications for d in p.disciplines()]
    for per_model in zip(*runs):  # the same specification in every model
        if not all(_required_but_empty(s) for s in per_model):
            continue
        spec = per_model[0]
        row = {
            "specification": spec.name,
            "description": spec.description,
            "applies_to": ", ".join(facet_label(f) for f in spec.applicability),
            "reason": "the IDS requires at least one, and no model has any",
        }
        if not any(s.is_ifc_version for s in per_model):
            schemas = sorted({p.open_model(d).schema_identifier for d in p.disciplines()})
            row["note"] = f"written for {_versions(spec)}, {'this model is' if len(schemas) == 1 else 'the models are'} {', '.join(schemas)}: read the result with care"
        out.append(row)
    return out


def _words(v) -> str:
    """A name in an IDS: plain text, or a restriction (several classes, a pattern for property sets) in words."""
    options = getattr(v, "options", None)
    if options is None:
        return "" if v is None else str(v)
    parts = []
    for key, x in options.items():
        xs = [str(y) for y in (x if isinstance(x, list) else [x])]
        if key == "enumeration":
            parts.append(" or ".join(xs[:6]) + (f" or {len(xs) - 6} more" if len(xs) > 6 else ""))
        else:
            parts.append(f"{key} {' and '.join(xs)}")
    return ", ".join(parts)


def facet_label(facet) -> str:
    name = type(facet).__name__
    if name == "Property":
        return f"{_words(facet.propertySet)}.{_words(facet.baseName)}"
    if name == "Attribute":
        return f"attribute {_words(facet.name)}"
    if name == "Classification":
        return f"classification {_words(facet.system)}".strip()
    if name == "PartOf":
        return f"part of {_words(facet.name)}"
    if name == "Material":
        return "material"
    if name == "Entity":
        return _words(facet.name)
    return name


RANGE = {"minInclusive": "from", "minExclusive": "over", "maxInclusive": "up to", "maxExclusive": "under"}


def _single(facet) -> str | None:
    """The one value a requirement accepts, if it accepts exactly one."""
    v = getattr(facet, "value", None)
    options = getattr(v, "options", None)
    if options is None:
        return None if v is None else str(v)
    listed = options.get("enumeration")
    listed = listed if isinstance(listed, list) or listed is None else [listed]
    return str(listed[0]) if listed and len(listed) == 1 else None


def accepts(facet) -> str:
    """What a requirement accepts, in words: any value, exactly one, a list, a pattern, a range, a length."""
    if (one := _single(facet)) is not None:
        return f"exactly {one!r}"
    options = getattr(getattr(facet, "value", None), "options", None)
    if not options:
        return "any value"
    parts = []
    for key, v in options.items():
        vs = v if isinstance(v, list) else [v]
        if key == "enumeration":
            parts.append("one of " + ", ".join(repr(str(x)) for x in vs[:12]) + (f" and {len(vs) - 12} more" if len(vs) > 12 else ""))
        elif key == "pattern":
            parts.append("the pattern " + " and ".join(str(x) for x in vs))
        elif key in RANGE:
            parts.append(f"{RANGE[key]} {vs[0]}")
        else:
            parts.append(f"{key} {vs[0]}")
    return ", ".join(parts)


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
        prohibited = spec.get_usage() == "prohibited"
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
                    for r in ([] if prohibited else spec.requirements)
                ]
                + [{"requirement": NOT_ALLOWED, "failed": failed, "samples": [{**element_ref(x), "reason": NOT_ALLOWED} for x in spec.applicable_entities[:samples]]}] * prohibited,
                **({"prohibited": True} if prohibited else {}),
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
            if spec.get_usage() == "prohibited":
                rows = [{**element_ref(x), "requirement": NOT_ALLOWED, "reason": NOT_ALLOWED} for x in spec.applicable_entities]
            page = {"specification": spec.name, "total": len(rows), "offset": offset, "items": rows[offset : offset + limit]}
            if _required_but_empty(spec) and (gone := next((x for x in ids_missing(project) if x["specification"] == spec.name), None)):
                page["note"] = f"Failed without elements: {gone['reason']}."
            return page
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
    """Requirements that passed IDS whose values look empty, placeholder or suspiciously uniform, each with what the
    rule accepts. A rule that accepts exactly one value is left out: that value everywhere is what it asked for.
    So is one whose elements a stricter rule of the same IDS checks too: that rule says what is wrong with them."""
    found = []
    if _p(project).ids_file is None:
        return found
    specs = ids_run(discipline, project).specifications
    strict: dict[str, set] = {}  # requirement -> the elements a rule with a list, a pattern or a range looks at
    for spec in specs:
        for r in spec.requirements:
            if accepts(r) != "any value":
                strict.setdefault(facet_label(r), set()).update(spec.applicable_entities)
    for spec in specs:
        for r in spec.requirements:
            passed = list(r.passed_entities)
            if not passed:
                continue
            if accepts(r) == "any value" and strict.get(facet_label(r), set()).issuperset(passed):
                continue
            if _single(r) is not None:
                continue
            kind = type(r).__name__
            if kind == "Property" and isinstance(r.propertySet, str) and isinstance(r.baseName, str):
                p = profile_values(passed, r.propertySet, r.baseName)
            elif kind == "Classification":
                p = profile_classification(passed, r.system if isinstance(r.system, str) else None)
            else:
                continue
            if p["flags"]:
                found.append({"specification": spec.name, "requirement": facet_label(r), "passed": len(passed), "accepts": accepts(r), **p})
    return found

