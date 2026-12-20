"""The issue list: the reviewer's judgement, one issue per thing a consultant has to fix or decide.

The checks produce evidence; issues are written by the reviewer (Claude through the MCP server, or a person). They
are kept in out/issues.json and shown in the report, grouped by who has to act.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from . import elements as selectors
from .models import OUT

FILE = OUT / "issues.json"
SEVERITIES = ("blocker", "major", "minor")


def load() -> list[dict]:
    return json.loads(FILE.read_text()) if FILE.exists() else []


def _save(items: list[dict]) -> None:
    OUT.mkdir(exist_ok=True)
    FILE.write_text(json.dumps(items, indent=2, ensure_ascii=False))


def record(
    consultant: str, title: str, detail: str, evidence: str, severity: str = "major", models: list[str] | None = None, elements: list[dict] | None = None
) -> dict:
    """`elements`: selectors for the elements the issue is about (see elements.py), checked before the issue is kept."""
    if severity not in SEVERITIES:
        raise ValueError(f"severity must be one of {SEVERITIES}")
    checked = selectors.check(elements)
    items = load()
    issue = {
        "id": max((i["id"] for i in items), default=0) + 1,
        "consultant": consultant.strip(),
        "severity": severity,
        "title": title.strip(),
        "detail": detail.strip(),
        "evidence": evidence.strip(),
        "models": models or sorted({e["discipline"] for e in checked}),
        "elements": checked,
        "recorded": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _save(items + [issue])
    return issue


def remove(issue_id: int) -> bool:
    items = load()
    kept = [i for i in items if i["id"] != issue_id]
    _save(kept)
    return len(kept) < len(items)


def clear() -> int:
    n = len(load())
    _save([])
    return n
