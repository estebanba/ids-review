"""The models under review: where they are, opened once per process and kept open.

A model file is `models/<Project>_<Discipline>.ifc`. Opening a large IFC is the slow part, so every model is opened
at most once and held (IfcTester's results point into the open file; a closed file breaks them).
"""

from __future__ import annotations

import os
from collections import Counter
from functools import cache
from pathlib import Path

import ifcopenshell
import ifcopenshell.util.unit

ROOT = Path(os.environ.get("IDS_REVIEW_HOME", Path(__file__).resolve().parents[2]))
MODELS = ROOT / "models"
IDS_FILE = ROOT / "ids" / "clinic.ids"
OUT = ROOT / "out"

ORDER = ["Architectural", "Structural", "HVAC", "Plumbing", "Electrical"]
REFERENCE = "Architectural"  # the model the others are compared with


def disciplines() -> list[str]:
    found = [p.stem.split("_", 1)[1] for p in MODELS.glob("*.ifc") if "_" in p.stem]
    return sorted(found, key=lambda d: (ORDER.index(d) if d in ORDER else len(ORDER), d))


def model_path(discipline: str) -> Path:
    for p in MODELS.glob(f"*_{discipline}.ifc"):
        return p
    raise KeyError(f"No model for discipline {discipline!r}. Available: {', '.join(disciplines()) or 'none'}")


@cache
def open_model(discipline: str) -> ifcopenshell.file:
    return ifcopenshell.open(str(model_path(discipline)))


def metres(model: ifcopenshell.file) -> float:
    """Factor from the model's length unit to metres."""
    return ifcopenshell.util.unit.calculate_unit_scale(model)


def length_unit(model: ifcopenshell.file) -> str:
    u = ifcopenshell.util.unit.get_project_unit(model, "LENGTHUNIT")
    return f"{(u.Prefix or '').lower()}{u.Name.lower()}" if u else "unknown"


def summary(discipline: str, top: int = 8) -> dict:
    m = open_model(discipline)
    p = model_path(discipline)
    header = m.header.file_name
    products = Counter(e.is_a() for e in m.by_type("IfcProduct") if not e.is_a("IfcOpeningElement"))
    return {
        "discipline": discipline,
        "file": p.name,
        "size_mb": round(p.stat().st_size / 1e6, 1),
        "schema": m.schema,
        "authoring_tool": header.preprocessor_version or header.originating_system,
        "ifc_exporter": header.originating_system,
        "exported": header.time_stamp,
        "length_unit": length_unit(m),
        "storeys": len(m.by_type("IfcBuildingStorey")),
        "spaces": len(m.by_type("IfcSpace")),
        "elements": sum(products.values()),
        "top_classes": dict(products.most_common(top)),
    }
