"""The issue list: the reviewer's judgement, one issue per thing a consultant has to fix or decide.

The checks produce evidence; issues are written by the reviewer (an agent through the MCP server, or a person). Where
they are kept is the project's `IssueStore`: by default `out/issues.json` (`JsonIssues`); an app can keep them in
memory (`MemoryIssues`) or give its own store (any object with `load`, `add`, `remove` and `clear`).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from . import elements as selectors
from .models import Project, _p

SEVERITIES = ("blocker", "major", "minor")
# how long an issue's text may be: a title is a line, a consultant a name, the rest a few paragraphs
LIMITS = {"title": 200, "consultant": 80, "detail": 4000, "evidence": 4000}


class IssueStore(Protocol):
    def load(self) -> list[dict]: ...
    def add(self, issue: dict) -> dict: ...  # gives the issue its id (the highest so far + 1) and keeps it
    def remove(self, issue_id: int) -> bool: ...
    def clear(self) -> int: ...


class MemoryIssues:
    """Issues kept in a list, for an app or a test."""

    def __init__(self, items: list[dict] | None = None) -> None:
        self.items = list(items or [])

    def load(self) -> list[dict]:
        return list(self.items)

    def _keep(self, items: list[dict]) -> None:
        self.items = items

    def add(self, issue: dict) -> dict:
        items = self.load()
        issue = {"id": max((i["id"] for i in items), default=0) + 1, **issue}
        self._keep(items + [issue])
        return issue

    def remove(self, issue_id: int) -> bool:
        items = self.load()
        kept = [i for i in items if i["id"] != issue_id]
        self._keep(kept)
        return len(kept) < len(items)

    def clear(self) -> int:
        n = len(self.load())
        self._keep([])
        return n


class JsonIssues(MemoryIssues):
    """Issues in a JSON file (out/issues.json), read and written on every call."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> list[dict]:
        return json.loads(self.path.read_text()) if self.path.exists() else []

    def _keep(self, items: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(items, indent=2, ensure_ascii=False))


def load(project: Project | None = None) -> list[dict]:
    return _p(project).issues.load()


def record(
    consultant: str,
    title: str,
    detail: str,
    evidence: str,
    severity: str = "major",
    models: list[str] | None = None,
    elements: list[dict] | None = None,
    project: Project | None = None,
) -> dict:
    """`elements`: selectors for the elements the issue is about (see elements.py), checked before the issue is kept."""
    if severity not in SEVERITIES:
        raise ValueError(f"severity must be one of {SEVERITIES}")
    fields = {"consultant": consultant.strip(), "title": title.strip(), "detail": detail.strip(), "evidence": evidence.strip()}
    for k in ("consultant", "title"):
        if not fields[k]:
            raise ValueError(f"{k} is empty")
    for k, n in LIMITS.items():
        if len(fields[k]) > n:
            raise ValueError(f"{k} is {len(fields[k]):,} characters; keep it under {n:,}")
    checked = selectors.check(elements, project)
    return _p(project).issues.add(
        {
            "consultant": fields["consultant"],
            "severity": severity,
            "title": fields["title"],
            "detail": fields["detail"],
            "evidence": fields["evidence"],
            "models": models or sorted({e["discipline"] for e in checked}),
            "elements": checked,
            "recorded": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    )


def remove(issue_id: int, project: Project | None = None) -> bool:
    return _p(project).issues.remove(issue_id)


def clear(project: Project | None = None) -> int:
    return _p(project).issues.clear()
