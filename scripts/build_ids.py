"""Write ids/clinic.ids: the information requirements the Clinic models are reviewed against.

The requirements are generic delivery requirements of the kind a client's information requirements would set for a
coordination model. They are written for this sample, not taken from any real project. One IDS covers all five
disciplines: a specification only applies to the models that contain its entities.
"""

from pathlib import Path

from ifctester import ids

OUT = Path(__file__).resolve().parent.parent / "ids" / "clinic.ids"
V = ["IFC2X3"]


def spec(name: str, description: str, entity: str, *requirements, instructions: str | None = None) -> ids.Specification:
    s = ids.Specification(name=name, ifcVersion=V, description=description, instructions=instructions)
    s.applicability.append(ids.Entity(name=entity))
    s.requirements.extend(requirements)
    return s


def main() -> None:
    doc = ids.Ids(
        title="Medical-Dental Clinic: coordination model requirements",
        description="Sample requirements for reviewing the five discipline models of the buildingSMART Clinic dataset.",
        author="esteban.basili@ids-review.example",
        version="0.1",
        purpose="Coordination",
        milestone="Design development",
    )
    doc.specifications += [
        spec(
            "Spaces have a number and a name",
            "Every space carries its room number (Name) and its use (LongName), so disciplines can refer to the same room.",
            "IFCSPACE",
            ids.Attribute(name="Name"),
            ids.Attribute(name="LongName"),
        ),
        spec(
            "Spaces belong to a storey",
            "Every space is placed in a building storey.",
            "IFCSPACE",
            ids.PartOf(name="IFCBUILDINGSTOREY", relation="IFCRELAGGREGATES"),
        ),
        spec(
            "Walls say whether they are external and load-bearing",
            "Thermal and structural coordination need both flags on every wall.",
            "IFCWALLSTANDARDCASE",
            ids.Property(propertySet="Pset_WallCommon", baseName="IsExternal", dataType="IFCBOOLEAN"),
            ids.Property(propertySet="Pset_WallCommon", baseName="LoadBearing", dataType="IFCBOOLEAN"),
        ),
        spec(
            "Walls have a material",
            "Quantities and the structural model need the wall build-up.",
            "IFCWALLSTANDARDCASE",
            ids.Material(),
        ),
        spec(
            "Doors have a fire rating",
            "Fire compartments are checked against the door schedule; a blank value is a decision still to make.",
            "IFCDOOR",
            ids.Property(propertySet="Pset_DoorCommon", baseName="FireRating", dataType="IFCLABEL"),
        ),
        spec(
            "Windows say whether they are external",
            "Facade quantities and thermal checks select windows by this flag.",
            "IFCWINDOW",
            ids.Property(propertySet="Pset_WindowCommon", baseName="IsExternal", dataType="IFCBOOLEAN"),
        ),
        spec(
            "Columns have a material",
            "The structural model must say what each member is made of.",
            "IFCCOLUMN",
            ids.Material(),
        ),
        spec(
            "Beams have a material",
            "The structural model must say what each member is made of.",
            "IFCBEAM",
            ids.Material(),
        ),
        spec(
            "Terminals are classified",
            "Air terminals, fixtures and outlets carry a classification reference, so they can be counted and handed over.",
            "IFCFLOWTERMINAL",
            ids.Classification(system="UniFormat"),
            instructions="Use UniFormat (the system the models already carry) and fill in the code.",
        ),
        spec(
            "Every element sits on a storey",
            "Distribution elements are contained in a building storey, so they can be coordinated floor by floor.",
            "IFCFLOWSEGMENT",
            ids.PartOf(name="IFCBUILDINGSTOREY", relation="IFCRELCONTAINEDINSPATIALSTRUCTURE"),
        ),
    ]
    OUT.parent.mkdir(exist_ok=True)
    doc.to_xml(str(OUT))
    print(f"wrote {OUT.relative_to(OUT.parent.parent)} ({len(doc.specifications)} specifications)")


if __name__ == "__main__":
    main()
