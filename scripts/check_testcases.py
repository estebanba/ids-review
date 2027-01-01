"""Run buildingSMART's own IDS test cases through the whole review and compare each answer with the expected one.

    uv run python scripts/check_testcases.py

The cases are pairs of a small IDS and a small IFC file, named for the result: pass-, fail-, or invalid- (an IDS nothing
can satisfy, so it has to fail). They are downloaded once into out/ (not committed) from https://github.com/buildingSMART/IDS,
at a fixed commit, so a change in the results is a change here. KNOWN lists the cases IfcTester, which runs the IDS,
answers differently. Ends with an error if any other case differs, or if one in KNOWN no longer does.
"""

from __future__ import annotations

import io
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from ids_review import report, review
from ids_review.models import Project

COMMIT = "600ff43819c98de7d5e7a541f63eee65929a18c4"  # 23 Dec 2026
URL = f"https://codeload.github.com/buildingSMART/IDS/tar.gz/{COMMIT}"
OUT = Path(__file__).resolve().parent.parent / "out" / "ids-testcases" / COMMIT[:7]
TOLERANCE = "tolerance/pass-comparison_tolerance_for_floating_point_"
KNOWN = {  # with IfcTester 0.9.0
    # real numbers are compared more strictly than the tolerance the standard asks for
    *(f"{TOLERANCE}{n}_{end}_bound" for end in ("lower", "upper") for n in (
        "negative_high_number", "negative_low_number", "negative_one", "one", "positive_high_number", "positive_low_number", "zero")),
    # an optional attribute that is empty
    "attribute/pass-an_optional_attribute_passes_if_null",
    "ids/pass-specification_optionality_and_facet_optionality_can_be_combined",
    # several patterns are read as "all of them", not "any of them"
    "restriction/pass-regex_patterns_work_in_OR_1_3",
    "restriction/pass-regex_patterns_work_in_OR_2_3",
    # IfcTester stops: material properties in IFC2X3
    "property/pass-material_properties_are_supported_under_ifc2x3_via_extendedmaterialproperties",
    # whole numbers written with decimals are accepted
    "attribute/invalid-integers_cannot_be_expressed_as_floating_point_numbers_2_2",
    "property/invalid-integer_values_cannot_be_stored_with_decimal_2_4",
    "property/invalid-integer_values_cannot_be_stored_with_decimal_3_4",
}


def fetch() -> None:
    if OUT.exists():
        return
    print(f"fetch {URL}")
    with urllib.request.urlopen(URL, timeout=60) as r, tarfile.open(fileobj=io.BytesIO(r.read())) as t:
        files = [m for m in t.getmembers() if m.isfile() and m.name.split("/")[1] == "Tests" and m.name.endswith((".ids", ".ifc"))]
        with tempfile.TemporaryDirectory() as tmp:
            for m in files:
                m.name = "/".join(m.name.split("/")[2:])
                t.extract(m, tmp, filter="data")
            shutil.copytree(tmp, OUT)


def run(ids_file: Path) -> tuple[str, str, str]:
    """A case, the expected result, and what the review says, in the totals and on the page."""
    case = f"{ids_file.parent.name}/{ids_file.stem}"
    expected = "pass" if ids_file.name.startswith("pass-") else "fail"
    try:
        with tempfile.TemporaryDirectory() as out:
            p = Project.from_files({"Model": ids_file.with_suffix(".ifc")}, ids_file, out)
            r = review.run(p)
            failed, shown = r["totals"]["ids_failed"] > 0, "class='fail'" in report.ids_matrix(r).split("<div class='legend'>")[0]
            report.render(r, p)
    except Exception as x:
        return case, expected, f"stopped: {str(x)[:160]}"
    return case, expected, ("fail" if failed else "pass") if failed == shown else "the report and the totals differ"


def main() -> None:
    fetch()
    files = sorted(f for f in OUT.glob("*/*.ids") if f.with_suffix(".ifc").exists())
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(run, files, chunksize=8))
    differ = {case: (expected, got) for case, expected, got in rows if expected != got}
    kinds = Counter(f.name.split("-")[0] for f in files)
    print(f"{len(rows)} cases ({', '.join(f'{n} {k}' for k, n in kinds.most_common())}): {len(rows) - len(differ)} as expected, {len(differ)} not")
    new, gone = sorted(set(differ) - KNOWN), sorted(KNOWN - set(differ))
    for case in new:
        print(f"DIFFERS  {case}: expected {differ[case][0]}, got {differ[case][1]}")
    for case in gone:
        print(f"RESOLVED {case}: take it out of KNOWN")
    if new or gone or not rows:
        sys.exit(1)
    print(f"ok: the {len(differ)} are the known differences in IfcTester")


if __name__ == "__main__":
    main()
