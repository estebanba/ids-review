"""Two sets of models reviewed in one process, each with its own issues, without touching the default project."""

from __future__ import annotations

import asyncio
import json

import pytest

from ids_review import issues, report, review, tools
from ids_review.issues import LIMITS, MemoryIssues
from ids_review.models import IDS_FILE, MODELS, Project, default
from ids_review.server import server


@pytest.fixture(scope="module")
def two(tmp_path_factory):
    a = Project.from_files(
        {d: MODELS / f"Clinic_{d}.ifc" for d in ("Architectural", "Structural")},
        IDS_FILE,
        tmp_path_factory.mktemp("a"),
        store=MemoryIssues(),
    )
    b = Project.from_files(
        {d: MODELS / f"Clinic_{d}.ifc" for d in ("HVAC", "Plumbing")},
        IDS_FILE,
        tmp_path_factory.mktemp("b"),
        name="Clinic services",
    )
    return a, b


def test_each_project_reviews_its_own_models(two):
    a, b = two
    ra, rb = review.run(a), review.run(b)
    assert ra["totals"]["models"] == rb["totals"]["models"] == 2
    assert [m["discipline"] for m in ra["models"]] == ["Architectural", "Structural"]
    assert ra["reference"] == "Architectural"
    assert rb["reference"] == "HVAC"  # no Architectural model: the first discipline is the reference
    assert ra["project"] == "Medical-Dental Clinic" and rb["project"] == "Clinic services"
    assert tools.compare_spaces("Plumbing", project=b)["reference"] == "HVAC"


def test_issues_stay_in_their_project(two):
    a, b = two
    before = default().issues.load()
    kept = tools.record_issue("Architect", "Doors without fire rating", "Add it.", "12 doors", project=a)
    assert kept["id"] == 1
    assert [i["title"] for i in issues.load(a)] == ["Doors without fire rating"]
    assert issues.load(b) == []
    assert default().issues.load() == before
    issues.record("MEP engineer", "Pipes", "Name the systems.", "3 pipes", project=b)
    assert json.loads((b.out / "issues.json").read_text())[0]["consultant"] == "MEP engineer"


def test_report_takes_a_title_and_a_filter(two):
    a, _ = two
    issues.record("Structural engineer", "Slabs", "Load bearing.", "2 slabs", "minor", project=a)
    r = review.run(a)
    page = report.render(r, a, title="Clinic, release 2", issues=lambda i: i["severity"] != "minor")
    assert "<title>ids-review: Clinic, release 2</title>" in page
    assert "Doors without fire rating" in page and "Slabs" not in page
    assert report.write(r, a).startswith(str(a.out))


def test_record_refuses_empty_and_long_text(two):
    a, _ = two
    with pytest.raises(ValueError):
        issues.record(" ", "Title", "", "", project=a)
    with pytest.raises(ValueError):
        issues.record("Architect", "x" * (LIMITS["title"] + 1), "", "", project=a)


def test_server_serves_one_project_and_hides_the_argument(two):
    a, _ = two
    s = server(lambda: a)
    listed = asyncio.run(s.list_tools())
    assert len(listed) == len(tools.TOOLS) == 13
    assert all("project" not in t.input_schema["properties"] for t in listed)
    result = asyncio.run(s.call_tool("list_models", {}))
    assert "Structural" in str(result) and "HVAC" not in str(result)
