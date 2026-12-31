"""Cross-model checks: do the discipline models describe the same building?

IDS validates one file against a specification. It has no way to compare two files, so storeys that are named
differently, units that differ, a site in another place, or rooms numbered differently across disciplines all pass.
These checks produce the evidence; whether a difference matters is the reviewer's call.
"""

from __future__ import annotations

import math
import re
from difflib import SequenceMatcher

import ifcopenshell.util.placement

from .models import Project, _p, length_unit, metres

TOLERANCE_M = 0.05  # storeys closer than this are the same level


# ---------- storeys ----------


def compare_storeys(project: Project | None = None) -> dict:
    """Every level found in any model, with each model's storey name at that level (or none). A model without any
    storeys (a landscape, say) has no levels to miss: it is named in `without_storeys` instead of flagged at each one."""
    p = _p(project)
    per_model = {}
    for d in p.disciplines():
        m = p.open_model(d)
        k = metres(m)
        per_model[d] = sorted(((s.Name or "", round((s.Elevation or 0) * k, 3) + 0.0) for s in m.by_type("IfcBuildingStorey")), key=lambda x: x[1])
    without = [d for d, rows in per_model.items() if not rows]
    levels: list[float] = []
    for rows in per_model.values():
        for _, z in rows:
            if not any(abs(z - l) <= TOLERANCE_M for l in levels):
                levels.append(z)
    levels.sort()
    table = []
    for z in levels:
        names = {d: next((n for n, e in rows if abs(e - z) <= TOLERANCE_M), None) for d, rows in per_model.items()}
        present = {n for n in names.values() if n is not None}
        flags = []
        if len(present) > 1:
            flags.append("names differ")
        if missing := [d for d, n in names.items() if n is None and d not in without]:
            flags.append("missing in " + ", ".join(missing))
        table.append({"elevation_m": z, "names": names, "flags": flags})
    return {"tolerance_m": TOLERANCE_M, "levels": table, "consistent": all(not r["flags"] for r in table), **({"without_storeys": without} if without else {})}


# ---------- units and georeference ----------


def _degrees(compound) -> float | None:
    if not compound:
        return None
    parts = list(compound) + [0] * (4 - len(compound))
    d, m, s, millionths = parts[:4]
    sign = -1 if any(p < 0 for p in parts[:4]) else 1
    return sign * (abs(d) + abs(m) / 60 + (abs(s) + abs(millionths) / 1e6) / 3600)


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def compare_georeference(project: Project | None = None) -> dict:
    """Length unit, site location, site origin and true north per model, and how far each is from the reference."""
    p = _p(project)
    rows = {}
    for d in p.disciplines():
        m = p.open_model(d)
        k = metres(m)
        site = (m.by_type("IfcSite") or [None])[0]
        origin = ifcopenshell.util.placement.get_local_placement(site.ObjectPlacement)[:3, 3] * k if site and site.ObjectPlacement else None
        ctx = next((c for c in m.by_type("IfcGeometricRepresentationContext") if c.ContextType == "Model"), None)
        north = ctx.TrueNorth.DirectionRatios[:2] if ctx and ctx.TrueNorth else (0.0, 1.0)  # unset = +Y = 0°
        rows[d] = {
            "length_unit": length_unit(m),
            "latitude": _degrees(site.RefLatitude) if site else None,
            "longitude": _degrees(site.RefLongitude) if site else None,
            "ref_elevation_m": round((site.RefElevation or 0) * k, 3) if site else None,
            "site_origin_m": [round(float(v), 3) for v in origin] if origin is not None else None,
            "true_north_deg": round(math.degrees(math.atan2(-north[0], north[1])), 2) + 0.0,
            "true_north_set": bool(ctx and ctx.TrueNorth),
        }
    ref = rows.get(p.reference) or next(iter(rows.values()))
    for d, r in rows.items():
        flags = []
        if r["length_unit"] != ref["length_unit"]:
            flags.append(f"unit is {r['length_unit']}, reference is {ref['length_unit']}")
        if None not in (r["latitude"], r["longitude"], ref["latitude"], ref["longitude"]):
            km = _km((r["latitude"], r["longitude"]), (ref["latitude"], ref["longitude"]))
            r["km_from_reference"] = round(km, 2)
            if km > 0.1:
                flags.append(f"site is {km:.1f} km from the reference model's site")
        if r["site_origin_m"] != ref["site_origin_m"]:
            flags.append("site origin differs")
        if r["true_north_deg"] != ref["true_north_deg"]:
            flags.append(f"true north {r['true_north_deg']}°, reference {ref['true_north_deg']}°")
        r["flags"] = flags
    return {"reference": p.reference, "models": rows, "consistent": all(not r["flags"] for r in rows.values())}


# ---------- spaces ----------

KINDS = {
    "different_name": "same number, a different name: a different room or a changed use?",
    "renumbered": "the same room under a differently written number",
    "missing": "in the reference model, not in this one",
    "extra": "in this model, not in the reference",
    "spelling": "same number, the name spelt differently",
    "punctuation": "same number, the name differs only in spacing or punctuation",
}


def _key(s: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def _spaces(discipline: str, project: Project | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    for s in _p(project).open_model(discipline).by_type("IfcSpace"):
        out.setdefault((s.Name or "").strip(), (s.LongName or "").strip())
    return out


def compare_spaces(
    discipline: str, against: str | None = None, kinds: list[str] | None = None, limit: int = 25, offset: int = 0, project: Project | None = None
) -> dict:
    """Spaces of one model matched to the reference (or `against`) by number, each difference classified."""
    against = against or _p(project).reference
    ref, other = _spaces(against, project), _spaces(discipline, project)
    if not other:
        return {"discipline": discipline, "reference": against, "spaces": 0, "skipped": "this model has no spaces", "counts": {}, "total": 0, "items": []}
    diffs = []
    only_ref = {n: v for n, v in ref.items() if n not in other}
    only_other = {n: v for n, v in other.items() if n not in ref}
    for n in sorted(set(ref) & set(other)):
        a, b = ref[n], other[n]
        if a == b:
            continue
        if _key(a) == _key(b):
            kind = "punctuation"
        elif SequenceMatcher(None, _key(a), _key(b)).ratio() >= 0.8:
            kind = "spelling"
        else:
            kind = "different_name"
        diffs.append({"kind": kind, "number": n, "reference": a, "this_model": b})
    by_key = {_key(n): n for n in only_ref}
    for n, name in sorted(only_other.items()):
        match = by_key.pop(_key(n), None)
        if match is not None:
            diffs.append({"kind": "renumbered", "number": n, "reference_number": match, "reference": only_ref.pop(match), "this_model": name})
        else:
            diffs.append({"kind": "extra", "number": n, "reference": None, "this_model": name})
    for n, name in sorted(only_ref.items()):
        diffs.append({"kind": "missing", "number": n, "reference": name, "this_model": None})
    order = list(KINDS)
    diffs.sort(key=lambda x: (order.index(x["kind"]), x["number"]))
    counts = {k: sum(1 for x in diffs if x["kind"] == k) for k in KINDS}
    chosen = [x for x in diffs if not kinds or x["kind"] in kinds]
    return {
        "discipline": discipline,
        "reference": against,
        "spaces": len(other),
        "reference_spaces": len(ref),
        "identical": sum(1 for n in set(ref) & set(other) if ref[n] == other[n]),
        "counts": {k: v for k, v in counts.items() if v},
        "kinds": KINDS,
        "total": len(chosen),
        "offset": offset,
        "items": chosen[offset : offset + limit],
    }
