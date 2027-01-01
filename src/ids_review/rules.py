"""From a finding to a rule: what a review found once, the next IDS checks by itself.

The reviewer proposes a rule (`propose`): a class, one requirement (a property, an attribute or a classification) and
what it accepts (a list of values or a pattern). The rule is tried on the models under review at once, so the proposal
carries what it would have caught. A person accepts, changes or rejects it (`ids-review-rules`, never a tool of the
agent), and the accepted ones are written into a new IDS beside the report. The IDS the review used is not changed: its
specifications are copied as they are, and each new one says which finding it came from.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import ifcopenshell
import ifcopenshell.util.classification
import ifcopenshell.util.element
from ifctester import ids

from . import elements as selectors
from .checks import _code, _squash, accepts
from .models import Project, _p

NS = "http://standards.buildingsmart.org/IDS"
VERSIONS = {"IFC2X3": "IFC2X3", "IFC4": "IFC4", "IFC4X3": "IFC4X3_ADD2", "IFC4X3_ADD2": "IFC4X3_ADD2"}
LIMITS = {"name": 200, "reason": 1000, "source": 300}
MAX_VALUES, MAX_CLASSES, SHOWN = 200, 40, 6


# ---------- where the proposals are kept ----------


def _path(p: Project) -> Path:
    return p.out / "rules.json"


def load(project: Project | None = None) -> list[dict]:
    f = _path(_p(project))
    return json.loads(f.read_text()) if f.exists() else []


def _keep(p: Project, rules: list[dict]) -> None:
    p.out.mkdir(parents=True, exist_ok=True)
    _path(p).write_text(json.dumps(rules, indent=2, ensure_ascii=False))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- the rule as an IDS specification ----------


def _classes(p: Project, entity: str) -> list[str]:
    """The class and its concrete subclasses in the models' IFC versions: an IDS matches the class named and no other,
    so a rule for IfcWall alone would pass over every IfcWallStandardCase."""
    found: set[str] = set()
    for d in p.disciplines():
        schema = ifcopenshell.schema_by_name(p.open_model(d).schema_identifier)
        try:
            todo = [schema.declaration_by_name(entity).as_entity()]
        except RuntimeError:
            continue  # not a class in this version; it may be one in another model's
        while todo:
            c = todo.pop()
            if c is None:
                continue
            if not c.is_abstract():
                found.add(c.name().upper())
            todo.extend(c.subtypes())
    if not found:
        raise ValueError(f"{entity!r} is not an IFC class in these models' versions")
    if len(found) > MAX_CLASSES:
        raise ValueError(f"{entity} covers {len(found)} classes: name a narrower one")
    return sorted(found)


def _value(x: object) -> str:
    if isinstance(x, bool):
        return str(x).lower()
    return str(int(x)) if isinstance(x, float) and x.is_integer() else str(x)


def _read(rule: dict, e) -> object:
    """The value an element has where the rule looks, or None."""
    if rule["property_set"]:
        return ifcopenshell.util.element.get_pset(e, rule["property_set"], rule["property"])
    if rule["attribute"]:
        return getattr(e, rule["attribute"], None)
    for r in ifcopenshell.util.classification.get_references(e):
        c = ifcopenshell.util.classification.get_classification(r)
        if _squash(getattr(c, "Name", "") or "") == _squash(rule["classification"]):
            return _code(r) or None
    return None


def _origin(findings: list[str]) -> str:
    return "" if not findings else f" From the finding{'s' if len(findings) > 1 else ''} " + ", ".join(f"“{t}”" for t in findings) + "."


def specification(rule: dict) -> ids.Specification:
    """The rule as a specification of its own, with where it comes from."""
    if rule["pattern"]:
        allowed = ids.Restriction(options={"pattern": rule["pattern"]}, base="string")
    elif len(rule["values"]) == 1:
        allowed = rule["values"][0]
    else:
        allowed = ids.Restriction(options={"enumeration": rule["values"]}, base=rule["base"])
    kw = {"value": allowed, "cardinality": "optional" if rule["only_if_present"] else "required"}
    if rule["property_set"]:
        facet = ids.Property(propertySet=rule["property_set"], baseName=rule["property"], dataType=rule["data_type"], **kw)
    elif rule["attribute"]:
        facet = ids.Attribute(name=rule["attribute"], **kw)
    else:
        facet = ids.Classification(system=rule["classification"], **kw)
    classes = rule["classes"]
    s = ids.Specification(
        name=rule["name"],
        ifcVersion=rule["ifc_versions"],
        description=f"{rule['reason']} Allowed values: {rule['source']}." + _origin(rule["findings"]),
    )
    s.applicability.append(ids.Entity(name=classes[0] if len(classes) == 1 else ids.Restriction(options={"enumeration": classes})))
    s.requirements.append(facet)
    return s


# ---------- the trial ----------


def trial(rule: dict, p: Project) -> dict:
    """The rule run on the models under review: what it would fail and on which values, whether that is what the findings
    were about, and which of the allowed values no model uses (nobody has confirmed those)."""
    models, failed, used = [], {}, set()
    for d in p.disciplines():
        doc = ids.Ids(title="trial")
        doc.specifications.append(specification(rule))
        try:
            doc.validate(p.open_model(d))
        except Exception as x:  # a pattern IDS can't read, a value of the wrong kind
            raise ValueError(f"The rule can't be run: {x}") from x
        s = doc.specifications[0]
        if not s.applicable_entities:
            continue
        bad = set(s.failed_entities)
        failed[d] = {e.GlobalId for e in bad}
        used |= {_value(v) for e in s.applicable_entities if (v := _read(rule, e)) is not None}
        values = Counter("(none)" if (v := _read(rule, e)) in (None, "") else _value(v) for e in bad)
        models.append(
            {
                "discipline": d,
                "checked": len(s.applicable_entities),
                "failed": len(bad),
                "failing_values": [{"value": v, "count": n} for v, n in values.most_common(SHOWN)],
            }
        )
    if not models:
        raise ValueError(f"No model has an element of {', '.join(rule['classes'][:3])}: the rule would check nothing")
    out = {"checked": sum(m["checked"] for m in models), "failed": sum(m["failed"] for m in models), "models": models}
    if rule["issue_ids"]:
        about: dict[str, set] = {}
        for sel in [x for i in p.issues.load() if i["id"] in rule["issue_ids"] for x in i.get("elements") or []]:
            about.setdefault(sel["discipline"], set()).update(selectors.resolve(sel, p)["global_ids"])
        if n := sum(len(v) for v in about.values()):
            caught = sum(len(v & failed.get(d, set())) for d, v in about.items())
            out["findings"] = {"elements": n, "caught": caught, "also_fails": out["failed"] - caught}
    if rule["values"]:
        out["values_in_no_model"] = [v for v in rule["values"] if v not in used]
    return out


# ---------- proposing ----------


def _text(k: str, v: str) -> str:
    v = " ".join((v or "").split())
    if not v:
        raise ValueError(f"{k} is empty")
    if len(v) > LIMITS[k]:
        raise ValueError(f"{k} is {len(v):,} characters; keep it under {LIMITS[k]:,}")
    return v


def _allowed(values: list | None, pattern: str | None) -> dict:
    if bool(values) == bool(pattern):
        raise ValueError("Give either values (a list) or a pattern")
    values = list(dict.fromkeys(_value(v).strip() for v in values or []))
    if any(not v for v in values):
        raise ValueError("An allowed value is empty")
    if len(values) > MAX_VALUES:
        raise ValueError(f"{len(values)} values: keep the list under {MAX_VALUES}, or give a pattern")
    return {"values": values, "pattern": pattern or None}


def _kind(p: Project, rule: dict) -> dict:
    """The property's IFC type in the models, when they agree on one, and the kind of value a list then holds."""
    types, base = set(), "string"
    if rule["property_set"]:
        for d in p.disciplines():
            for c in rule["classes"]:
                try:
                    elements = p.open_model(d).by_type(c, include_subtypes=False)
                except RuntimeError:
                    continue
                for e in elements:
                    found = ifcopenshell.util.element.get_pset(e, rule["property_set"], rule["property"], verbose=True)
                    if found and found.get("value_type"):
                        types.add(found["value_type"])
                    v = found.get("value") if found else None
                    if isinstance(v, bool):
                        base = "boolean"
                    elif isinstance(v, (int, float)) and base == "string":
                        base = "double" if isinstance(v, float) else "integer"
    if base == "boolean" and (rule["pattern"] or len(rule["values"]) > 1):
        raise ValueError("The property is a yes/no value: a rule can only ask for one of them (values: ['true'])")
    if base in ("double", "integer") and rule["pattern"]:
        raise ValueError("The property is a number: give the allowed values as a list")
    return {"data_type": types.pop().upper() if len(types) == 1 else None, "base": "string" if base == "boolean" else base}


def propose(
    name: str,
    entity: str,
    reason: str,
    source: str,
    values: list | None = None,
    pattern: str | None = None,
    property_set: str | None = None,
    property: str | None = None,
    attribute: str | None = None,
    classification: str | None = None,
    only_if_present: bool = False,
    issue_ids: list[int] | None = None,
    project: Project | None = None,
) -> dict:
    """Try a rule on the models and keep it as a proposal, with the result. Raises ValueError with what is wrong."""
    p = _p(project).ready()
    if bool(property_set) != bool(property):
        raise ValueError("A property needs both property_set and property")
    if sum(map(bool, (property_set, attribute, classification))) != 1:
        raise ValueError("Say where the rule looks: property_set and property, or attribute, or classification")
    titles = {i["id"]: i["title"] for i in p.issues.load()}
    issue_ids = list(dict.fromkeys(issue_ids or []))
    if unknown := [i for i in issue_ids if i not in titles]:
        raise ValueError(f"No issue {', '.join(map(str, unknown))}")
    rule = {
        "name": _text("name", name),
        "entity": entity,
        "classes": _classes(p, entity),
        "property_set": property_set or None,
        "property": property or None,
        "attribute": attribute or None,
        "classification": classification or None,
        **_allowed(values, pattern),
        "only_if_present": bool(only_if_present),
        "reason": _text("reason", reason),
        "source": _text("source", source).rstrip("."),
        "issue_ids": issue_ids,
        "findings": [titles[i] for i in issue_ids],
        "ifc_versions": sorted({VERSIONS.get(p.open_model(d).schema_identifier, p.open_model(d).schema) for d in p.disciplines()}),
        "base_ids": p.ids_file.name if p.ids_file else None,
    }
    rule |= _kind(p, rule)
    result = trial(rule, p)
    rules = load(p)
    same = [r for r in rules if _target(r) == _target(rule)]
    if done := next((r for r in same if r["status"] == "accepted"), None):
        raise ValueError(f"Rule {done['id']} ({done['name']!r}) already covers this and was accepted")
    before = [r["id"] for r in same if r["status"] == "rejected"]
    rules = [r for r in rules if not (r in same and r["status"] == "proposed")]  # a better proposal replaces the last one
    rule = {"id": max((r["id"] for r in load(p)), default=0) + 1, **rule, "status": "proposed", "proposed": _now(), "result": result}
    if before:
        rule["rejected_before"] = before
    _keep(p, rules + [rule])
    return rule


def _target(r: dict) -> tuple:
    return tuple(r["classes"]), r["property_set"], r["property"], r["attribute"], _squash(r["classification"] or ""), r["base_ids"]


def summary(r: dict) -> dict:
    """A rule as the tools answer with it."""
    where = f"{r['property_set']}.{r['property']}" if r["property_set"] else f"attribute {r['attribute']}" if r["attribute"] else f"classification {r['classification']}"
    out = {"id": r["id"], "status": r["status"], "name": r["name"], "applies_to": r["entity"], "requirement": where}
    out |= {"accepts": accepts(specification(r).requirements[0]), "source": r["source"], "findings": r["findings"], "result": r["result"]}
    return out | ({"rejected_before": r["rejected_before"]} if r.get("rejected_before") else {})


# ---------- the person's part ----------


def _get(rules: list[dict], rule_id: int) -> dict:
    r = next((r for r in rules if r["id"] == rule_id), None)
    if r is None:
        raise ValueError(f"No rule {rule_id}")
    return r


def change(rule_id: int, values: list | None = None, pattern: str | None = None, project: Project | None = None) -> dict:
    """Other allowed values for a rule, tried again on the models."""
    p = _p(project)
    rules = load(p)
    r = _get(rules, rule_id)
    new = r | _allowed(values, pattern) | {"source": "set by the reviewer"}
    new |= _kind(p, new)
    r |= new | {"result": trial(new, p)}
    _keep(p, rules)
    return r


def decide(rule_ids: list[int], status: str, project: Project | None = None) -> list[dict]:
    if status not in ("accepted", "rejected", "proposed"):
        raise ValueError("status must be accepted, rejected or proposed")
    p = _p(project)
    rules = load(p)
    for r in [_get(rules, i) for i in rule_ids]:
        r |= {"status": status, "decided": _now()}
    _keep(p, rules)
    return rules


def next_name(p: Project) -> str:
    """clinic.ids -> clinic-r2.ids -> clinic-r3.ids; without an IDS, <project>-r1.ids."""
    if p.ids_file is None:
        return (re.sub(r"[^\w-]+", "-", p.name).strip("-") or "project") + "-r1.ids"
    m = re.fullmatch(r"(.*)-r(\d+)", p.ids_file.stem)
    return f"{m[1]}-r{int(m[2]) + 1}.ids" if m else f"{p.ids_file.stem}-r2.ids"


def write(project: Project | None = None) -> Path | None:
    """The next IDS: this one's specifications as they are, then the accepted rules. None if no rule is accepted (and
    a file written before is taken away, so it can't be mistaken for the current one)."""
    p = _p(project)
    base = p.ids_file.name if p.ids_file else None
    chosen = [r for r in load(p) if r["status"] == "accepted" and r["base_ids"] == base]
    f = p.out / next_name(p)
    if not chosen:
        f.unlink(missing_ok=True)
        return None
    new = ids.Ids(title=p.name if p.ids_file is None else "new")
    new.specifications += [specification(r) for r in chosen]
    for prefix, uri in (("", NS), ("xs", "http://www.w3.org/2001/XMLSchema"), ("xsi", "http://www.w3.org/2001/XMLSchema-instance")):
        ET.register_namespace(prefix, uri)
    root = ET.fromstring(new.to_string())
    if p.ids_file is not None:
        added = list(root.find(f"{{{NS}}}specifications"))
        root = ET.parse(p.ids_file).getroot()
        root.find(f"{{{NS}}}specifications").extend(added)
    ET.indent(root)
    p.out.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(f, encoding="utf-8", xml_declaration=True)
    ids.open(str(f), validate=True)
    return f
