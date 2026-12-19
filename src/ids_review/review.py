"""The whole deterministic review in one structure: what the report shows next to the reviewer's issues."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from . import checks, federation
from .models import IDS_FILE, OUT, REFERENCE, disciplines, summary


def run() -> dict:
    ds = disciplines()
    ids_by_model = {d: checks.ids_summary(d) for d in ds}
    hollow = {d: checks.hollow_passes(d) for d in ds}
    spaces = {d: federation.compare_spaces(d, limit=60) for d in ds if d != REFERENCE}
    storeys = federation.compare_storeys()
    geo = federation.compare_georeference()
    ids_failed = sum(s["failed"] for rows in ids_by_model.values() for s in rows)
    ids_checked = sum(s["applicable"] for rows in ids_by_model.values() for s in rows)
    return {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ids_file": IDS_FILE.name,
        "reference": REFERENCE,
        "models": [summary(d) for d in ds],
        "ids": ids_by_model,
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


def write(review: dict) -> str:
    OUT.mkdir(exist_ok=True)
    p = OUT / "review.json"
    p.write_text(json.dumps(review, indent=2, ensure_ascii=False, default=str))
    return str(p)
