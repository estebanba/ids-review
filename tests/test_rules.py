"""From a finding to an IDS rule: proposed, tried on the models, accepted by a person, caught in the next round."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET

import ifcopenshell
import ifcopenshell.guid
import pytest
from ifctester import ids

from ids_review import checks, cli, issues, report, review, rules, tools
from ids_review.models import Project

NS = "{http://standards.buildingsmart.org/IDS}"


def add(f, cls, name, pset=None, **props):
    e = f.create_entity(cls, GlobalId=ifcopenshell.guid.new(), Name=name)
    if props:
        kind = {bool: "IfcBoolean", float: "IfcReal", str: "IfcLabel"}
        ps = [f.create_entity("IfcPropertySingleValue", Name=k, NominalValue=f.create_entity(kind[type(v)], v)) for k, v in props.items()]
        s = f.create_entity("IfcPropertySet", GlobalId=ifcopenshell.guid.new(), Name=pset, HasProperties=ps)
        f.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[e], RelatingPropertyDefinition=s)
    return e


@pytest.fixture
def folder(tmp_path):
    f = ifcopenshell.file(schema="IFC4")
    metre = f.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    f.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), UnitsInContext=f.create_entity("IfcUnitAssignment", Units=[metre]))
    for i in range(12):
        add(f, "IfcDoor", f"D{i}", "Pset_DoorCommon", FireRating="Fire Rating")
    add(f, "IfcWall", "W1", "Pset_WallCommon", LoadBearing=True, Width=0.2)
    add(f, "IfcWallStandardCase", "W2", "Pset_WallCommon", LoadBearing=False, Width=0.3)
    f.write(str(tmp_path / "house.ifc"))
    doc, s = ids.Ids(title="House"), ids.Specification(name="Doors have a rating", ifcVersion=["IFC4"], description="Loose.")
    s.applicability.append(ids.Entity(name="IFCDOOR"))
    s.requirements.append(ids.Property(propertySet="Pset_DoorCommon", baseName="FireRating", dataType="IFCLABEL"))
    doc.specifications.append(s)
    doc.to_xml(str(tmp_path / "house.ids"))
    return tmp_path


DOORS = {"name": "Door ratings from a list", "entity": "IfcDoor", "reason": "A rating must be usable.", "source": "to be confirmed",
         "property_set": "Pset_DoorCommon", "property": "FireRating"}


def test_a_finding_becomes_a_rule_the_next_round_catches(folder):
    p = Project.from_folder(folder)
    before = (folder / "house.ids").read_bytes()
    assert len(checks.hollow_passes("house", p)) == 1 and checks.ids_summary("house", project=p)[0]["failed"] == 0
    door = {"discipline": "house", "specification": "Doors have a rating", "which": "passed"}
    i = issues.record("Architect", "Placeholder ratings", "d", "e", elements=[door], project=p)
    r = tools.propose_rule(**DOORS, values=["F30", "F60"], issue_ids=[i["id"]], project=p)
    assert r["result"]["findings"] == {"elements": 12, "caught": 12, "also_fails": 0}
    assert r["result"]["values_in_no_model"] == ["F30", "F60"]
    assert rules.write(p) is None  # proposed is not accepted
    rules.decide([r["id"]], "accepted", p)
    f = rules.write(p)
    assert f.name == "house-r2.ids" and (folder / "house.ids").read_bytes() == before
    old, new = (ET.canonicalize(ET.tostring(ET.parse(x).getroot().find(f"{NS}specifications")[0]), strip_text=True) for x in (folder / "house.ids", f))
    assert old == new  # the client's specification, as it was
    p2 = Project.from_folder(folder, f, folder / "r2")
    rows = {s["specification"]: s for s in checks.ids_summary("house", project=p2)}
    assert rows["Door ratings from a list"]["failed"] == 12 and "Placeholder ratings" in rows["Door ratings from a list"]["description"]
    assert checks.hollow_passes("house", p2) == []  # the stricter rule says it now
    assert rules.next_name(p2) == "house-r3.ids"
    assert "Rules for the next IDS" in report.render(review.run(p), p) and "Rules for the next IDS" not in report.render(review.run(p2), p2)


def test_subclasses_are_checked_too(folder):
    p = Project.from_folder(folder)
    r = tools.propose_rule("Bearing", "IfcWall", "r", "s", ["true"], property_set="Pset_WallCommon", property="LoadBearing", project=p)
    assert (r["result"]["checked"], r["result"]["failed"]) == (2, 1)


def test_numbers(folder):
    p = Project.from_folder(folder)
    r = tools.propose_rule("Widths", "IfcWall", "r", "s", ["0.2", "0.4"], property_set="Pset_WallCommon", property="Width", project=p)
    assert r["result"]["failed"] == 1 and r["result"]["values_in_no_model"] == ["0.4"]
    rules.decide([r["id"]], "accepted", p)
    assert rules.write(p)


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"values": None}, "either values"),
        ({"pattern": "F.*"}, "either values"),
        ({"attribute": "Name"}, "where the rule looks"),
        ({"property": None}, "both property_set and property"),
        ({"entity": "IfcBanana"}, "not an IFC class"),
        ({"entity": "IfcProduct"}, "narrower"),
        ({"entity": "IfcWindow"}, "check nothing"),
        ({"values": None, "pattern": "[A-"}, "can't be run"),
        ({"issue_ids": [9]}, "No issue 9"),
        ({"source": " "}, "source is empty"),
        ({"entity": "IfcWall", "property_set": "Pset_WallCommon", "property": "LoadBearing"}, "yes/no"),
    ],
)
def test_what_is_refused(folder, change, why):
    p = Project.from_folder(folder)
    with pytest.raises(ValueError, match=why):
        tools.propose_rule(**(DOORS | {"values": ["F30", "F60"]} | change), project=p)
    assert rules.load(p) == []


def test_proposing_again(folder):
    p = Project.from_folder(folder)
    tools.propose_rule(**DOORS, values=["F30"], project=p)
    b = tools.propose_rule(**DOORS, pattern="F[0-9]+", project=p)
    assert [r["id"] for r in rules.load(p)] == [b["id"]]  # the better one replaces it
    rules.decide([b["id"]], "rejected", p)
    c = tools.propose_rule(**DOORS, values=["F30"], project=p)
    assert c["rejected_before"] == [b["id"]]
    rules.decide([c["id"]], "accepted", p)
    with pytest.raises(ValueError, match="already covers"):
        tools.propose_rule(**DOORS, values=["F90"], project=p)


def test_the_persons_command(folder, monkeypatch, capsys):
    def run(*args):
        monkeypatch.setattr(sys, "argv", ["ids-review-rules", str(folder), *args])
        cli.rules_main()
        return capsys.readouterr().out

    assert "No rules proposed yet" in run()
    tools.propose_rule(**DOORS, values=["F30"], project=Project.from_folder(folder))
    assert "None accepted yet" in run()
    assert "one of 'F30', 'Fire Rating'" in run("--values", "1", "F30", "Fire Rating")
    assert "house-r2.ids" in run("--accept", "1") and (folder / "out" / "house-r2.ids").is_file()
    assert "None accepted yet" in run("--reject", "1") and not (folder / "out" / "house-r2.ids").exists()
    with pytest.raises(SystemExit, match="No rule 7"):
        run("--accept", "7")


def test_without_an_ids_the_rules_start_one(folder):
    (folder / "house.ids").unlink()
    p = Project.from_folder(folder)
    rules.decide([tools.propose_rule(**DOORS, values=["F30"], project=p)["id"]], "accepted", p)
    assert rules.write(p).name.endswith("-r1.ids")


def test_the_agent_cannot_accept():
    assert {"propose_rule", "list_rules"} <= set(tools.TOOLS) and not {"accept_rule", "decide", "write_ids"} & set(tools.TOOLS)


def test_a_rule_from_several_findings(folder):
    p = Project.from_folder(folder)
    doors = [d.GlobalId for d in p.open_model("house").by_type("IfcDoor")]
    a, b = (issues.record("Architect", t, "d", "e", elements=[{"discipline": "house", "global_ids": g}], project=p)["id"] for t, g in (("North", doors[:5]), ("South", doors[5:10])))
    r = tools.propose_rule(**DOORS, values=["F30"], issue_ids=[a, b], project=p)
    assert r["findings"] == ["North", "South"] and r["result"]["findings"] == {"elements": 10, "caught": 10, "also_fails": 2}
    rules.decide([r["id"]], "accepted", p)
    assert "From the findings “North”, “South”" in rules.write(p).read_text()
