"""Command line: run the deterministic review and write the report (no model needed).

    ids-review [folder]        # <folder>/out/review.json and report.html (with any issues already recorded)
    ids-review-rules [folder]  # the rules the agent proposed for the next IDS: accept, change or reject them
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import report, review, rules
from .models import Project, ProjectError, default

FOLDER = """The folder holds the IFC files of one building, one per discipline, either directly or in models/.
<Project>_<Discipline>.ifc names the discipline (Clinic_HVAC.ifc is HVAC). An .ids file, beside them or in ids/, is
optional: without one, only the comparison of the models runs. Without a folder: IDS_REVIEW_HOME, this repository's
own folders, or the current folder."""


def parser(prog: str, description: str) -> argparse.ArgumentParser:
    a = argparse.ArgumentParser(prog=prog, description=description, epilog=FOLDER)
    a.add_argument("folder", nargs="?", type=Path, help="the folder with the IFC models")
    a.add_argument("--ids", type=Path, metavar="FILE", help="the IDS to check against, if it isn't in the folder")
    a.add_argument("--reference", metavar="NAME", help="the discipline the others are compared with (the architect's by default)")
    a.add_argument("--out", type=Path, metavar="FOLDER", help="where the report and the issues go (<folder>/out by default)")
    return a


def project_of(a: argparse.Namespace) -> Project:
    if not (a.folder or a.ids or a.reference or a.out):
        return default()
    from .models import ROOT

    p = Project.from_folder(a.folder or ROOT, a.ids, a.out, **({"reference": a.reference} if a.reference else {}))
    if a.reference and p.models and p.reference != a.reference:
        sys.exit(f"No model for the reference {a.reference!r}. The models are: {', '.join(p.disciplines())}.")
    return p


def main() -> None:
    a = parser("ids-review", "Check IFC models against an IDS, compare them with each other, and write a report.").parse_args()
    t = time.time()
    try:
        p = project_of(a).ready()
        r = review.run(p)
    except ProjectError as x:
        sys.exit(str(x))
    print(f"models  {', '.join(p.disciplines())} (compared with {p.reference})")
    print(f"ids     {p.ids_file or 'none: only the comparison of the models'}")
    print(f"review  {review.write(r, p)}")
    print(f"report  {report.write(r, p)}")
    notes = sorted({s["note"] for rows in (*r["ids"].values(), r.get("ids_missing", [])) for s in rows if s.get("note")})
    for n in notes:
        print(f"note    the IDS was {n}")
    tot = r["totals"]
    print(
        f"{tot['models']} models, "
        + (f"{tot['ids_checked']} IDS checks ({tot['ids_failed']} failed), {tot['hollow_passes']} hollow passes, " if p.ids_file else "")
        + f"{tot['storey_levels_inconsistent']} inconsistent levels, "
        f"{tot['georeference_flags']} georeference flags, {tot['space_differences']} room differences "
        f"in {time.time() - t:.1f}s"
    )


def rules_main() -> None:
    a = parser("ids-review-rules", "The rules proposed for the next IDS. Accepted ones are written into a new IDS file in the output folder.")
    a.add_argument("--accept", type=int, nargs="+", metavar="ID", default=[])
    a.add_argument("--reject", type=int, nargs="+", metavar="ID", default=[])
    a.add_argument("--values", nargs="+", metavar=("ID", "VALUE"), help="replace a rule's allowed values and try it again")
    a.add_argument("--pattern", nargs=2, metavar=("ID", "PATTERN"), help="replace them by a pattern and try it again")
    a = a.parse_args()
    try:
        p = project_of(a).ready()
        if both := set(a.accept) & set(a.reject):
            sys.exit(f"Both accepted and rejected: {', '.join(map(str, sorted(both)))}")
        for given in (a.values, a.pattern):
            if given and not given[0].isdigit():
                sys.exit(f"{given[0]!r} is not a rule's number")
        if a.values:
            if len(a.values) < 2:
                sys.exit("--values needs the rule's number and at least one value")
            rules.change(int(a.values[0]), values=a.values[1:], project=p)
        if a.pattern:
            rules.change(int(a.pattern[0]), pattern=a.pattern[1], project=p)
        rules.decide(a.accept, "accepted", p)
        rules.decide(a.reject, "rejected", p)
        shown = [rules.summary(r) for r in rules.load(p)]
        f = rules.write(p) if shown else None
    except ValueError as x:
        sys.exit(str(x))
    if not shown:
        print("No rules proposed yet. Ask your agent, after a review: “Turn what you found into rules for the next IDS.”")
        return
    for r in shown:
        t = r["result"]
        print(f"{r['id']:>3}  {r['status']:9} {r['name']}")
        print(f"     {r['applies_to']}, {r['requirement']}: {r['accepts']}")
        print(f"     values: {r['source']}" + (f"; in no model yet: {', '.join(t['values_in_no_model'][:12])}" if t.get("values_in_no_model") else ""))
        n = t.get("findings")
        print(f"     would have failed {t['failed']:,} of {t['checked']:,}" + (f"; {n['caught']:,} of the findings' {n['elements']:,} elements, {n['also_fails']:,} others" if n else ""))
    if f:
        print(f"\nnext IDS  {f}\nCheck the next delivery with: ids-review <folder> --ids {f}")
    else:
        print("\nNone accepted yet: ids-review-rules <folder> --accept ID")
