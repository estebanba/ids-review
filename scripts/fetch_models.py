"""Download the Medical-Dental Clinic sample models into models/ (not committed: ~120 MB).

Source: BSI (2020) "Medical-Dental Test Files," buildingSMART International,
https://github.com/buildingsmart-community/Community-Sample-Test-Files
Licence: CC BY 4.0. The files are used unchanged.
"""

import sys
import urllib.request
from pathlib import Path

BASE = (
    "https://media.githubusercontent.com/media/buildingsmart-community/Community-Sample-Test-Files/main/"
    "IFC%202.3.0.1%20(IFC%202x3)/Medical-Dental%20Clinic/"
)
DISCIPLINES = ["Architectural", "Structural", "HVAC", "Plumbing", "Electrical"]
OUT = Path(__file__).resolve().parent.parent / "models"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for d in DISCIPLINES:
        target = OUT / f"Clinic_{d}.ifc"
        if target.exists() and target.stat().st_size > 1_000_000:
            print(f"have  {target.name}")
            continue
        print(f"fetch {target.name} …", end="", flush=True)
        urllib.request.urlretrieve(f"{BASE}Clinic_{d}.ifc", target)
        if target.stat().st_size < 1_000_000:  # an LFS pointer, not the model
            sys.exit(f"\n{target.name} looks like a Git LFS pointer, not a model")
        print(f" {target.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
