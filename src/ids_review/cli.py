"""Command line: run the deterministic review and write the report (no Claude needed).

    uv run ids-review          # out/review.json and out/report.html (with any issues already recorded)
"""

from __future__ import annotations

import time

from . import report, review


def main() -> None:
    t = time.time()
    r = review.run()
    print(f"review  {review.write(r)}")
    print(f"report  {report.write(r)}")
    tot = r["totals"]
    print(
        f"{tot['models']} models, {tot['ids_checked']} IDS checks ({tot['ids_failed']} failed), "
        f"{tot['hollow_passes']} hollow passes, {tot['storey_levels_inconsistent']} inconsistent levels, "
        f"{tot['georeference_flags']} georeference flags, {tot['space_differences']} room differences "
        f"in {time.time() - t:.1f}s"
    )
