"""The whole deterministic review in one structure: what the report shows next to the reviewer's issues."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from . import checks, federation
from .models import Project, _p, summary


def run(project: Project | None = None) -> dict:
    p = _p(project)
    ds = p.disciplines()
    ids_by_model = {d: checks.ids_summary(d, project=p) for d in ds}
    missing = checks.ids_missing(p)  # each counts as one failed check of the delivery
    hollow = {d: checks.hollow_passes(d, p) for d in ds}
    spaces = {d: federation.compare_spaces(d, limit=60, project=p) for d in ds if d != p.reference}
    storeys = federation.compare_storeys(p)
    geo = federation.compare_georeference(p)
    ids_failed = sum(s["failed"] for rows in ids_by_model.values() for s in rows) + len(missing)
    ids_checked = sum(s["applicable"] for rows in ids_by_model.values() for s in rows) + len(missing)
    return {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project": p.name,
        "ids_file": p.ids_file.name if p.ids_file else None,
        "reference": p.reference,
        "models": [summary(d, project=p) for d in ds],
        "ids": ids_by_model,
        **({"ids_missing": missing} if missing else {}),
        "hollow": hollow,
        "storeys": storeys,
        "georeference": geo,
        "spaces": spaces,
        "totals": {
            "models": len(ds),
            "ids_checked": ids_checked,
            "ids_failed": ids_failed,
            "hollow_passes": sum(len(v) for v in hollow.values()),
            "storey_levels_inconsistent": sum(1 for r in storeys["levels"] if r["flags"]),
            "georeference_flags": sum(len(r["flags"]) for r in geo["models"].values()),
            "space_differences": sum(sum(s["counts"].values()) for s in spaces.values()),
        },
    }


def write(review: dict, project: Project | None = None) -> str:
    out = _p(project).out
    out.mkdir(parents=True, exist_ok=True)
    p = out / "review.json"
    p.write_text(json.dumps(review, indent=2, ensure_ascii=False, default=str))
    return str(p)
