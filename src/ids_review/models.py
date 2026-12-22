"""The models under review: a `Project` (which files, which IDS, which model is the reference, where outputs go),
each model opened once and kept open.

A project from a folder reads `models/<Project>_<Discipline>.ifc` and `ids/*.ids` under it, and writes to `out/`.
That folder is `IDS_REVIEW_HOME` (this repository by default): the CLI and the MCP server use it, as before. An app
that reviews several sets of models in one process makes a `Project` for each (`Project.from_files`) and passes it
to the checks; every function that reads a model takes `project=` and falls back to the default one.

Opening a large IFC is the slow part, so each project opens a model at most once and holds it (IfcTester's results
point into the open file; a closed file breaks them). A project that is no longer used is freed with its models.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import ifcopenshell
import ifcopenshell.util.unit

if TYPE_CHECKING:
    from .issues import IssueStore

ROOT = Path(os.environ.get("IDS_REVIEW_HOME", Path(__file__).resolve().parents[2]))
MODELS = ROOT / "models"
IDS_FILE = ROOT / "ids" / "clinic.ids"
OUT = ROOT / "out"

ORDER = ["Architectural", "Structural", "HVAC", "Plumbing", "Electrical"]
REFERENCE = "Architectural"  # the model the others are compared with, when there is one


def _ordered(ds) -> list[str]:
    return sorted(ds, key=lambda d: (ORDER.index(d) if d in ORDER else len(ORDER), d))


def ids_title(ids_file: Path) -> str | None:
    """The project name an IDS gives in its title ("Medical-Dental Clinic: coordination model requirements")."""
    try:
        m = re.search(r"<(?:\w+:)?title>(.*?)</(?:\w+:)?title>", ids_file.read_text(errors="replace")[:4000], re.S)
    except OSError:
        return None
    return (m.group(1).split(":")[0].strip() or None) if m else None


@dataclass(eq=False)
class Project:
    """One set of discipline models reviewed against one IDS."""

    models: dict[str, Path]  # discipline -> IFC file
    ids_file: Path
    out: Path  # where the review, the report and (by default) the issues are written
    reference: str = REFERENCE
    name: str = ""
    store: IssueStore | None = None  # where issues are kept; by default out/issues.json
    _open: dict = field(default_factory=dict, repr=False)
    _ids: dict = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.models = {d: Path(p) for d, p in self.models.items()}
        self.ids_file, self.out = Path(self.ids_file), Path(self.out)
        if self.models and self.reference not in self.models:
            self.reference = self.disciplines()[0]
        self.name = self.name or ids_title(self.ids_file) or "IFC models"

    @classmethod
    def from_folder(cls, root: Path | str, **kw) -> Project:
        """`models/<Project>_<Discipline>.ifc`, the IDS in `ids/` (clinic.ids if there are several), output in `out/`."""
        root = Path(root)
        models = {p.stem.split("_", 1)[1]: p for p in sorted((root / "models").glob("*.ifc")) if "_" in p.stem}
        idss = sorted((root / "ids").glob("*.ids"))
        ids_file = next((p for p in idss if p.name == "clinic.ids"), idss[0] if idss else root / "ids" / "clinic.ids")
        return cls(models, ids_file, root / "out", **kw)

    @classmethod
    def from_files(cls, models: dict[str, Path | str], ids_file: Path | str, out: Path | str | None = None, **kw) -> Project:
        """Models given one by one (discipline -> file), as an app keeps its uploads or versions."""
        out = Path(out) if out else Path(next(iter(models.values()))).parent / "out"
        return cls({d: Path(p) for d, p in models.items()}, Path(ids_file), out, **kw)

    @property
    def issues(self) -> IssueStore:
        if self.store is None:
            from .issues import JsonIssues

            self.store = JsonIssues(self.out / "issues.json")
        return self.store

    def disciplines(self) -> list[str]:
        return _ordered(self.models)

    def model_path(self, discipline: str) -> Path:
        if discipline not in self.models:
            raise KeyError(f"No model for discipline {discipline!r}. Available: {', '.join(self.disciplines()) or 'none'}")
        return self.models[discipline]

    def open_model(self, discipline: str) -> ifcopenshell.file:
        if discipline not in self._open:
            self._open[discipline] = ifcopenshell.open(str(self.model_path(discipline)))
        return self._open[discipline]


@cache
def default() -> Project:
    """The project in `IDS_REVIEW_HOME`: what the CLI and the MCP server review."""
    return Project.from_folder(ROOT)


def _p(project: Project | None) -> Project:
    return project or default()


def disciplines(project: Project | None = None) -> list[str]:
    return _p(project).disciplines()


def model_path(discipline: str, project: Project | None = None) -> Path:
    return _p(project).model_path(discipline)


def open_model(discipline: str, project: Project | None = None) -> ifcopenshell.file:
    return _p(project).open_model(discipline)


def reference(project: Project | None = None) -> str:
    return _p(project).reference


def metres(model: ifcopenshell.file) -> float:
    """Factor from the model's length unit to metres."""
    return ifcopenshell.util.unit.calculate_unit_scale(model)


def length_unit(model: ifcopenshell.file) -> str:
    u = ifcopenshell.util.unit.get_project_unit(model, "LENGTHUNIT")
    return f"{(u.Prefix or '').lower()}{u.Name.lower()}" if u else "unknown"


def summary(discipline: str, top: int = 8, project: Project | None = None) -> dict:
    m = open_model(discipline, project)
    p = model_path(discipline, project)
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
