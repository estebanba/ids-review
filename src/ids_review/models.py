"""The models under review: a `Project` (which files, which IDS, which model is the reference, where outputs go),
each model opened once and kept open.

A project from a folder reads the IFC files in `models/` (or in the folder itself) and the IDS in `ids/` (or beside
them), and writes to `out/`. The IDS is optional: without one, only the checks across models run. The CLI and the MCP
server take the folder as an argument; without one they use `IDS_REVIEW_HOME`, this repository, or, when the package
is installed, the current folder. An app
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

_REPO = Path(__file__).resolve().parents[2]
ROOT = Path(os.environ.get("IDS_REVIEW_HOME") or (_REPO if (_REPO / "pyproject.toml").is_file() else Path.cwd()))
MODELS = ROOT / "models"
IDS_FILE = ROOT / "ids" / "clinic.ids"
OUT = ROOT / "out"

ORDER = ["Architectural", "Structural", "HVAC", "Plumbing", "Electrical"]
REFERENCE = "Architectural"  # the model the others are compared with, when there is one


def _ordered(ds) -> list[str]:
    return sorted(ds, key=lambda d: (ORDER.index(d) if d in ORDER else len(ORDER), d))


class ProjectError(ValueError):
    """The folder or a file in it can't be reviewed. The message says what to do about it."""


def _files(folder: Path, suffix: str) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() == suffix and p.is_file() and not p.name.startswith("."))


def discipline_names(files: list[Path]) -> dict[str, Path]:
    """What each model is called: `<Project>_<Discipline>` gives the discipline; other names lose the part they all
    share (`Building-Hvac`, `Building-Structural`). Names that would clash or end up empty stay whole."""
    stems = [f.stem for f in files]
    if all("_" in s for s in stems):
        names = [s.split("_", 1)[1] for s in stems]
    else:
        shared = re.match(r".*[-_. ]|", os.path.commonprefix(stems) if len(stems) > 1 else "").group()
        names = [s[len(shared):] for s in stems]
    if not all(names) or len({n.lower() for n in names}) < len(names):
        names = [f.name for f in files] if len(set(stems)) < len(stems) else stems
    return dict(zip(names, files))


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
    ids_file: Path | None  # None: no requirements to check, only the comparison of the models
    out: Path  # where the review, the report and (by default) the issues are written
    reference: str = REFERENCE
    name: str = ""
    store: IssueStore | None = None  # where issues are kept; by default out/issues.json
    folder: Path | None = None  # the folder it was read from, if any
    _open: dict = field(default_factory=dict, repr=False)
    _ids: dict = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.models = {d: Path(p) for d, p in self.models.items()}
        self.ids_file, self.out = Path(self.ids_file) if self.ids_file else None, Path(self.out)
        if self.models and self.reference not in self.models:
            ds = self.disciplines()  # "Architecture", "ARCH": the architect's model under another name
            self.reference = next((d for d in ds if d.lower().startswith("arch")), ds[0])
        self.name = self.name or (ids_title(self.ids_file) if self.ids_file else None) or "IFC models"

    @classmethod
    def from_folder(cls, root: Path | str, ids_file: Path | str | None = None, out: Path | str | None = None, **kw) -> Project:
        """The IFC files in `models/`, or in the folder itself; the IDS given, or the first in `ids/` or in the folder
        (clinic.ids if it is there), or none; output in `out/`."""
        root = Path(root)
        files = _files(root / "models", ".ifc") or _files(root, ".ifc")
        if ids_file is None:
            idss = _files(root / "ids", ".ids") or _files(root, ".ids")
            ids_file = next((p for p in idss if p.name == "clinic.ids"), idss[0] if idss else None)
        p = cls(discipline_names(files), ids_file, out or root / "out", **kw)
        if p.name == "IFC models":
            p.name = root.resolve().name or p.name
        p.folder = root
        return p

    def ready(self) -> Project:
        """This project, or a ProjectError that says why there is nothing to review."""
        if not self.models:
            where = f" in {self.folder} (or in {self.folder / 'models'})" if self.folder else ""
            raise ProjectError(f"No IFC models found{where}. Put the .ifc files of one building in a folder, one per discipline, and give that folder.")
        if self.ids_file and not self.ids_file.is_file():
            raise ProjectError(f"No IDS file at {self.ids_file}.")
        return self

    @classmethod
    def from_files(cls, models: dict[str, Path | str], ids_file: Path | str | None, out: Path | str | None = None, **kw) -> Project:
        """Models given one by one (discipline -> file), as an app keeps its uploads or versions."""
        out = Path(out) if out else Path(next(iter(models.values()))).parent / "out"
        return cls({d: Path(p) for d, p in models.items()}, ids_file, out, **kw)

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
            path = self.model_path(discipline)
            try:
                self._open[discipline] = ifcopenshell.open(str(path))
            except (OSError, RuntimeError, ifcopenshell.Error) as x:
                raise ProjectError(f"{path.name} can't be read as an IFC file: {x or type(x).__name__}") from x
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
    projects = model.by_type("IfcProject")
    if not projects or not projects[0].UnitsInContext:
        return "unknown"
    u = ifcopenshell.util.unit.get_project_unit(model, "LENGTHUNIT")
    return f"{(getattr(u, 'Prefix', None) or '').lower()}{(u.Name or 'unknown').lower()}" if u else "unknown"  # no prefix: a foot, an inch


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
