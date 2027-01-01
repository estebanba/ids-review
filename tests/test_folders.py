"""Someone else's folder: any file names, any IFC version, with or without an IDS. Small models made here, so these
tests need no download."""

from __future__ import annotations

import asyncio
import json
import sys

import ifcopenshell
import ifcopenshell.guid
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from ifctester import ids

from ids_review import checks, cli, criteria, report, review, tools
from ids_review.models import Project, ProjectError, discipline_names
from ids_review.server import server


def model(path, storey: str | None = "Level 1", schema="IFC4", code=None):
    f = ifcopenshell.file(schema=schema)
    new = lambda cls, **kw: f.create_entity(cls, GlobalId=ifcopenshell.guid.new(), **kw)  # noqa: E731
    metre = f.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    new("IfcProject", Name="P", UnitsInContext=f.create_entity("IfcUnitAssignment", Units=[metre]))
    new("IfcSite", Name="S")
    if storey:
        new("IfcBuildingStorey", Name=storey, Elevation=0.0)
    if code is not None:
        door = new("IfcDoor", Name="D")
        field = "Identification" if schema != "IFC2X3" else "ItemReference"
        ref = f.create_entity("IfcClassificationReference", **{field: code}, Name="Doors")
        new("IfcRelAssociatesClassification", RelatedObjects=[door], RelatingClassification=ref)
    f.write(str(path))
    return path


@pytest.fixture
def folder(tmp_path):
    model(tmp_path / "Tower-Architecture.ifc")
    model(tmp_path / "Tower-Hvac.IFC", storey="Ground floor")
    return tmp_path


def names(tmp_path, *files):
    return list(discipline_names([tmp_path / f for f in files]))


def test_names(tmp_path):
    assert names(tmp_path, "Clinic_HVAC.ifc", "Clinic_MEP_Pipes.ifc") == ["HVAC", "MEP_Pipes"]
    assert names(tmp_path, "Building-Hvac.ifc", "Building-Structural.ifc") == ["Hvac", "Structural"]
    assert names(tmp_path, "arch.ifc", "mep.ifc") == ["arch", "mep"]
    assert names(tmp_path, "tower.ifc") == ["tower"]
    assert names(tmp_path, "A_Walls.ifc", "B_Walls.ifc") == ["A_Walls", "B_Walls"]  # would clash: kept whole


def test_a_flat_folder_without_an_ids(folder):
    p = Project.from_folder(folder).ready()
    assert set(p.models) == {"Architecture", "Hvac"} and p.reference == "Architecture" and p.ids_file is None
    r = review.run(p)
    assert r["totals"]["ids_checked"] == 0 and r["totals"]["storey_levels_inconsistent"] == 1
    page = report.render(r, p)
    assert "Nothing hollow found" not in page and "five" not in page
    assert "No IDS was given" in page and "0.0%" not in page and "Can these two models be federated?" in page
    assert "skipped" in tools.run_ids("Hvac", project=p) and "skipped" in tools.hollow_passes(project=p)
    with pytest.raises(ProjectError, match="no IDS"):
        tools.ids_failures("Hvac", "Doors", project=p)
    text = criteria.instructions(p)
    assert "Architecture is the reference model." in text and "has no IDS" in text


def test_the_report_loads_nothing_from_the_web(folder):
    p = Project.from_folder(folder)
    page = report.render(review.run(p), p)
    assert "http" not in page.split("</style>")[0] and "<link" not in page and "src:url(data:font/woff2" in page


def test_one_model(tmp_path):
    model(tmp_path / "house.ifc")
    p = Project.from_folder(tmp_path)
    assert "Can this model be federated?" in report.render(review.run(p), p)


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4", "IFC4X3"])
def test_classification_codes_in_every_version(tmp_path, schema):
    p = Project.from_files({"A": model(tmp_path / "a.ifc", schema=schema, code="Ss_25")}, None)
    assert checks.profile_classification(p.open_model("A").by_type("IfcDoor"))["codes"] == [{"value": "Ss_25", "count": 1}]


def test_messages_instead_of_errors(folder, tmp_path_factory, monkeypatch):
    empty = tmp_path_factory.mktemp("empty")

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["ids-review", *map(str, args)])
        with pytest.raises(SystemExit) as x:
            cli.main()
        return str(x.value)

    assert "No IFC models found" in run(empty)
    assert "No IDS file at" in run(folder, "--ids", empty / "none.ids")
    assert "The models are: Architecture, Hvac" in run(folder, "--reference", "HVAC")
    (empty / "x.ifc").write_text("not a model")
    assert "x.ifc can't be read" in run(empty)
    (empty / "bad.ids").write_text("not an ids")
    assert "bad.ids can't be read" in run(folder, "--ids", empty / "bad.ids")


def test_the_command_line_writes_the_report(folder, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["ids-review", str(folder)])
    cli.main()
    assert (folder / "out" / "report.html").is_file() and "2 models" in capsys.readouterr().out


def test_the_server_says_why_it_refuses(folder, tmp_path_factory):
    for p, call, why in (
        (Project.from_folder(tmp_path_factory.mktemp("none")), ("list_models", {}), "No IFC models found"),
        (Project.from_folder(folder), ("ids_failures", {"discipline": "Hvac", "specification": "x"}), "no IDS"),
        (Project.from_folder(folder), ("run_ids", {"discipline": "Hvac"}), None),
    ):
        s = server(lambda p=p: p)
        if why is None:
            assert "skipped" in str(asyncio.run(s.call_tool(*call)))
        else:
            with pytest.raises(ToolError, match=why):
                asyncio.run(s.call_tool(*call))


def test_a_model_without_storeys_misses_none(tmp_path):
    model(tmp_path / "T-Architecture.ifc")
    model(tmp_path / "T-Landscape.ifc", storey=None)
    p = Project.from_folder(tmp_path)
    r = review.run(p)
    assert r["storeys"]["consistent"] and r["storeys"]["without_storeys"] == ["Landscape"]
    page = report.render(r, p)
    assert "no storeys" in page and "Not as delivered" not in page


def test_a_missing_level_is_still_flagged(tmp_path):
    for name, z in (("T-Architecture", (0.0, 3.0)), ("T-Hvac", (0.0,))):
        f = ifcopenshell.open(str(model(tmp_path / f"{name}.ifc")))
        for e in z[1:]:
            f.create_entity("IfcBuildingStorey", GlobalId=ifcopenshell.guid.new(), Name="Level 2", Elevation=e)
        f.write(str(tmp_path / f"{name}.ifc"))
    r = review.run(Project.from_folder(tmp_path))
    assert [x["flags"] for x in r["storeys"]["levels"]] == [[], ["missing in Hvac"]]


@pytest.mark.parametrize(
    ("value", "rule", "hollow"),
    [
        (None, "any value", True),
        ({"enumeration": ["F30", "F60"]}, "one of 'F30', 'F60'", True),  # allowed, but the same on every door
        ({"pattern": "F[0-9]+"}, "the pattern F[0-9]+", True),
        ("F30", "exactly 'F30'", False),  # what the rule asked for
        ({"enumeration": ["F30"]}, "exactly 'F30'", False),
    ],
)
def test_a_hollow_pass_says_what_its_rule_accepts(tmp_path, value, rule, hollow):
    f = ifcopenshell.open(str(model(tmp_path / "a.ifc")))
    doors = [f.create_entity("IfcDoor", GlobalId=ifcopenshell.guid.new()) for _ in range(12)]
    rating = f.create_entity("IfcPropertySingleValue", Name="FireRating", NominalValue=f.create_entity("IfcLabel", "F30"))
    pset = f.create_entity("IfcPropertySet", GlobalId=ifcopenshell.guid.new(), Name="Pset_DoorCommon", HasProperties=[rating])
    f.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatedObjects=doors, RelatingPropertyDefinition=pset)
    f.write(str(tmp_path / "a.ifc"))
    doc, spec = ids.Ids(title="t"), ids.Specification(name="Doors", ifcVersion=["IFC4"])
    spec.applicability.append(ids.Entity(name="IFCDOOR"))
    required = ids.Restriction(options=value) if isinstance(value, dict) else value
    spec.requirements.append(ids.Property(propertySet="Pset_DoorCommon", baseName="FireRating", dataType="IFCLABEL", value=required))
    doc.specifications.append(spec)
    doc.to_xml(str(tmp_path / "a.ids"))
    p = Project.from_folder(tmp_path)
    assert checks.accepts(checks.ids_run("a", p).specifications[0].requirements[0]) == rule
    found = checks.hollow_passes("a", p)
    assert [h["accepts"] for h in found] == ([rule] if hollow else [])
    if hollow:
        assert "The rule accepts" in report.render(review.run(p), p)


def usage_ids(path, **rules):
    """An IDS with one specification per class: required (at least one), prohibited (none) or optional."""
    doc = ids.Ids(title="Usage")
    for cls, usage in rules.items():
        s = ids.Specification(name=f"{cls} {usage}", ifcVersion=["IFC4"])
        s.applicability.append(ids.Entity(name=cls.upper()))
        if usage != "prohibited":
            s.requirements.append(ids.Attribute(name="Name"))
        s.set_usage(usage)
        doc.specifications.append(s)
    doc.to_xml(str(path))


def test_what_the_ids_requires_to_exist_fails_only_when_no_model_has_it(tmp_path):
    model(tmp_path / "T-Architecture.ifc", code="A")  # the one door
    model(tmp_path / "T-Hvac.ifc")
    usage_ids(tmp_path / "r.ids", IfcDoor="required", IfcStair="required", IfcRamp="optional")
    p = Project.from_folder(tmp_path)
    r = review.run(p)
    assert [m["specification"] for m in r["ids_missing"]] == ["IfcStair required"]  # not the doors: Hvac needs none
    assert (r["totals"]["ids_checked"], r["totals"]["ids_failed"]) == (2, 1)
    page = report.render(r, p)
    assert "in no model" in page and "IFCSTAIR" in page and "IfcRamp" not in page and "50.0% of 2 checks" in page
    for d in p.disciplines():
        assert [m["applies_to"] for m in tools.run_ids(d, project=p)["required_but_missing"]] == ["IFCSTAIR"]
    assert "no model has any" in tools.ids_failures("Hvac", "IfcStair required", project=p)["note"]
    assert "note" not in tools.ids_failures("Hvac", "IfcDoor required", project=p)


def test_what_the_ids_prohibits_fails_where_it_is_found(tmp_path):
    model(tmp_path / "house.ifc", code="A")
    usage_ids(tmp_path / "r.ids", IfcDoor="prohibited", IfcStair="prohibited")
    p = Project.from_folder(tmp_path)
    r = review.run(p)
    assert (r["totals"]["ids_checked"], r["totals"]["ids_failed"]) == (1, 1) and "ids_missing" not in r
    assert "1 not allowed" in report.render(r, p)
    row = tools.run_ids("house", project=p)["specifications"][0]
    assert row["failed"] == 1 and row["requirements"][0]["samples"][0]["class"] == "IfcDoor"
    failing = tools.ids_failures("house", "IfcDoor prohibited", project=p)
    issue = tools.record_issue("Architect", "A door", "d", "e", elements=[{"discipline": "house", "specification": "IfcDoor prohibited", "which": "failed"}], project=p)
    assert failing["total"] == 1 and failing["items"][0]["name"] == "D" and issue["elements"][0]["count"] == 1


def test_a_model_without_a_project_or_units(tmp_path):
    f = ifcopenshell.file(schema="IFC4")
    f.create_entity("IfcWall", GlobalId=ifcopenshell.guid.new(), Name="W")
    f.write(str(tmp_path / "bare.ifc"))
    p = Project.from_folder(tmp_path)
    r = review.run(p)
    assert r["models"][0]["length_unit"] == "unknown" and "unknown" in report.render(r, p)


def test_a_model_in_feet(tmp_path):
    f = ifcopenshell.file(schema="IFC4")
    metre = f.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    foot = f.create_entity(
        "IfcConversionBasedUnit",
        Dimensions=f.create_entity("IfcDimensionalExponents", 1, 0, 0, 0, 0, 0, 0),
        UnitType="LENGTHUNIT",
        Name="FOOT",
        ConversionFactor=f.create_entity("IfcMeasureWithUnit", ValueComponent=f.create_entity("IfcLengthMeasure", 0.3048), UnitComponent=metre),
    )
    f.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), UnitsInContext=f.create_entity("IfcUnitAssignment", Units=[foot]))
    f.create_entity("IfcBuildingStorey", GlobalId=ifcopenshell.guid.new(), Name="Level 1", Elevation=10.0)
    f.write(str(tmp_path / "T-Hvac.ifc"))
    model(tmp_path / "T-Architecture.ifc", storey=None)
    r = review.run(Project.from_folder(tmp_path))
    assert r["georeference"]["models"]["Hvac"]["length_unit"] == "foot"
    assert "unit is foot, reference is metre" in r["georeference"]["models"]["Hvac"]["flags"]
    assert r["storeys"]["levels"][0]["elevation_m"] == 3.048


@pytest.mark.parametrize("specs, says", [(5, "one example"), (25, "only the requirements that failed"), (150, "counts only")])
def test_a_long_ids_gets_an_answer_an_agent_can_read(tmp_path, specs, says):
    f = ifcopenshell.open(str(model(tmp_path / "house.ifc")))
    for i in range(300):
        f.create_entity("IfcDoor", GlobalId=ifcopenshell.guid.new(), Name=f"A door with a rather long name, number {i}")
    f.write(str(tmp_path / "house.ifc"))
    doc = ids.Ids(title="Long")
    for i in range(specs):
        s = ids.Specification(name=f"Doors, part {i}", ifcVersion=["IFC4"], description="Why this is asked. " * 10)
        s.applicability.append(ids.Entity(name="IFCDOOR"))
        s.requirements += [ids.Property(propertySet="Custom", baseName=f"Property{n}", dataType="IFCLABEL") for n in range(4)]
        doc.specifications.append(s)
    doc.to_xml(str(tmp_path / "r.ids"))
    p = Project.from_folder(tmp_path)
    s = server(lambda: p)
    text = lambda name, **a: "".join(c.text for c in asyncio.run(s.call_tool(name, a)).content)  # noqa: E731
    answer = text("run_ids", discipline="house")
    assert len(answer) <= 20_000 and says in answer and f'"failed": {300 * specs}' in answer
    seen, offset = set(), 0
    while offset < 1200:  # the pages join up, whatever fits in each
        page = text("ids_failures", discipline="house", specification="Doors, part 0", limit=100, offset=offset)
        items = json.loads(page)["items"]
        assert len(page) <= 20_000 and items
        seen |= {(i["global_id"], i["requirement"]) for i in items}
        offset += len(items)
    assert len(seen) == 1200
