"""Which elements an issue is about: selectors the reviewer writes with an issue, resolved against the models.

A selector names one model and one way to pick its elements:

    {"discipline": "Architectural", "global_ids": ["2O2Fr$t4X7Zf8NOew3FLOH", ...]}   elements (or storeys) by GlobalId
    {"discipline": "Architectural", "specification": "Doors have a fire rating", "which": "passed"}
                                                         an IDS specification's failed, passed or applicable elements;
                                                         "property": "Pset_WallCommon.LoadBearing" names one of its
                                                         requirements (with "passed": the elements that passed it)
    {"discipline": "HVAC", "storeys": ["Roof - Mech"]}    storeys by name, as compare_storeys gives them
    {"discipline": "HVAC", "rooms": ["SC01", "2AC1"]}     rooms (IfcSpace) by number, as compare_spaces gives them
    {"discipline": "HVAC", "room_differences": ["renumbered", "different_name"]}
                                                          the rooms compare_spaces finds different (true: every kind)
    {"discipline": "Architectural", "entity": "IfcDoor"}  every element of a class (subclasses included)
    {"discipline": "HVAC"}                                the whole model (site, units, true north)

Issues keep the selectors, not the GlobalIds: a selector stays short when it means 2,081 elements, and the tools
answer with counts (evidence, not a dump). `resolve` gives the GlobalIds to whoever shows the elements.
"""

from __future__ import annotations

from .checks import facet_label, ids_run
from .models import Project, _p

WHICH = ("failed", "passed", "applicable")


def _spec(discipline: str, name: str, project: Project | None = None):
    for spec in ids_run(discipline, project).specifications:
        if spec.name.lower() == name.strip().lower():
            return spec
    names = [s.name for s in ids_run(discipline, project).specifications if s.applicable_entities]
    raise ValueError(f"No specification {name!r} applies to {discipline}. Specifications: {names}")


def _ids(elements) -> list[str]:
    return sorted({e.GlobalId for e in elements if getattr(e, "GlobalId", None)})


def resolve(selector: dict, project: Project | None = None) -> dict:
    """A selector checked against its model: a label in words, the GlobalIds it means, and any it couldn't find.
    Raises ValueError with what is wrong, so the reviewer can correct it."""
    p = _p(project)
    d = selector.get("discipline")
    if d not in p.disciplines():
        raise ValueError(f"Unknown discipline {d!r}. Models: {p.disciplines()}")
    m = p.open_model(d)
    if selector.get("global_ids"):
        found, missing = [], []
        for g in selector["global_ids"]:
            try:
                found.append(m.by_guid(g))
            except RuntimeError:
                missing.append(g)
        if not found:
            raise ValueError(f"None of these GlobalIds is in {d}: {missing[:5]}")
        if all(e.is_a("IfcBuildingStorey") for e in found):
            label = "Storey " + ", ".join(f"“{e.Name}”" for e in found)
        elif len(found) == 1:
            label = f"{found[0].is_a()} “{found[0].Name}”" if getattr(found[0], "Name", None) else found[0].is_a()
        else:
            label = f"{len(found):,} elements named by the reviewer"
        return {"discipline": d, "label": label, "global_ids": _ids(found), "missing": missing}
    if selector.get("specification"):
        which = selector.get("which") or "applicable"
        if which not in WHICH:
            raise ValueError(f"which must be one of {WHICH}")
        spec = _spec(d, selector["specification"], p)
        if which == "failed":
            els, label = spec.failed_entities, f"Failing “{spec.name}” in the IDS"
        elif which == "passed":
            props = [r for r in spec.requirements if type(r).__name__ == "Property"]
            if selector.get("property"):
                props = [r for r in props if facet_label(r).lower() == selector["property"].strip().lower()]
                if not props:
                    labels = [facet_label(r) for r in spec.requirements]
                    raise ValueError(f"“{spec.name}” has no requirement {selector['property']!r}. Requirements: {labels}")
                els = list(props[0].passed_entities)
            else:
                failed = set(spec.failed_entities)
                els = [e for e in spec.applicable_entities if e not in failed]
            # one property: name it, so whoever fixes the values knows which property
            label = f"Passed “{facet_label(props[0])}” in “{spec.name}”" if len(props) == 1 else f"Passed “{spec.name}”"
        else:
            els, label = spec.applicable_entities, f"Checked by “{spec.name}”"
        return {"discipline": d, "label": label, "global_ids": _ids(els), "missing": []}
    if selector.get("storeys"):
        want = {n.strip().lower() for n in selector["storeys"]}
        found = [s for s in m.by_type("IfcBuildingStorey") if (s.Name or "").strip().lower() in want]
        if not found:
            names = [s.Name for s in m.by_type("IfcBuildingStorey")]
            raise ValueError(f"No storey {selector['storeys']} in {d}. Storeys: {names}")
        return {"discipline": d, "label": "Storey " + ", ".join(f"“{s.Name}”" for s in found), "global_ids": _ids(found), "missing": []}
    if selector.get("rooms"):
        want = {n.strip() for n in selector["rooms"]}
        found = [s for s in m.by_type("IfcSpace") if (s.Name or "").strip() in want]
        if not found:
            raise ValueError(f"No room numbered {sorted(want)[:5]} in {d}")
        missing = sorted(want - {(s.Name or "").strip() for s in found})
        label = f"Room {found[0].Name}" if len(found) == 1 else f"{len(found)} rooms by number"
        return {"discipline": d, "label": label, "global_ids": _ids(found), "missing": missing}
    if selector.get("room_differences"):
        from .federation import KINDS, compare_spaces

        kinds = list(KINDS) if selector["room_differences"] is True else list(selector["room_differences"])
        rows = compare_spaces(d, p.reference, kinds, limit=10_000, project=p)["items"]
        numbers = {r["number"] for r in rows if r.get("this_model") is not None}
        found = [s for s in m.by_type("IfcSpace") if (s.Name or "").strip() in numbers]
        return {"discipline": d, "label": f"Rooms that differ from {p.reference} ({', '.join(kinds)})" if selector["room_differences"] is not True else f"Rooms that differ from {p.reference}", "global_ids": _ids(found), "missing": []}
    if selector.get("entity"):
        try:
            els = m.by_type(selector["entity"])
        except RuntimeError:
            raise ValueError(f"{selector['entity']!r} is not an IFC class in {m.schema}") from None
        if not els:
            raise ValueError(f"{d} has no {selector['entity']}")
        return {"discipline": d, "label": f"Every {selector['entity']}", "global_ids": _ids(els), "missing": []}
    return {"discipline": d, "label": "The whole model", "global_ids": [], "missing": [], "whole_model": True}


def check(selectors: list[dict] | None, project: Project | None = None) -> list[dict]:
    """Selectors as they are kept with an issue, each with its label and count. Raises ValueError if one is wrong."""
    out = []
    for s in selectors or []:
        r = resolve(s, project)
        kept = {k: s[k] for k in ("discipline", "global_ids", "specification", "which", "property", "storeys", "rooms", "room_differences", "entity") if s.get(k)}
        out.append(kept | {"label": r["label"], "count": len(r["global_ids"]), **({"missing": r["missing"]} if r["missing"] else {})})
    return out
