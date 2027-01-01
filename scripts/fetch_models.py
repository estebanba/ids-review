"""Download the sample models (not committed). Each is used unchanged, under its own licence.

    uv run python scripts/fetch_models.py          # the clinic: five models, about 120 MB, into models/
    uv run python scripts/fetch_models.py housing  # a housing project and its IDS, 43 MB, into samples/housing/

Clinic: BSI (2020) "Medical-Dental Test Files," buildingSMART International, CC BY 4.0,
https://github.com/buildingsmart-community/Community-Sample-Test-Files
Housing: the IDS of the MEI Edificación by buildingSMART Spain, CC BY 4.0, and an architectural model by the Àrea
Metropolitana de Barcelona (AMB), CC BY-ND 4.0 (share it only unchanged), https://github.com/buildingSMARTSpain/ids-mei-edificacion
"""

import argparse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLINIC = (
    "https://media.githubusercontent.com/media/buildingsmart-community/Community-Sample-Test-Files/main/"
    "IFC%202.3.0.1%20(IFC%202x3)/Medical-Dental%20Clinic/"
)
HOUSING = "https://raw.githubusercontent.com/buildingSMARTSpain/ids-mei-edificacion/d2ff9b2c3858357468a1d611100ebc76a011f9fe/"
SAMPLES = {
    "clinic": {f"models/Clinic_{d}.ifc": f"{CLINIC}Clinic_{d}.ifc" for d in ("Architectural", "Structural", "HVAC", "Plumbing", "Electrical")},
    "housing": {
        "samples/housing/Housing_Architecture.ifc": f"{HOUSING}model/20-900084_HabitatgesDotacionals_PE_ARQ_R24.ifc",
        "samples/housing/mei-edificacion.ids": f"{HOUSING}ids/MEIE01-BSSP-ZZZ-ZZZ-EIR-MIC-001-ControlBasicoMEI-AF-0100.ids",
    },
}


def main() -> None:
    a = argparse.ArgumentParser(description="Download the sample models.")
    a.add_argument("sample", nargs="?", choices=SAMPLES, default="clinic")
    for name, url in SAMPLES[a.parse_args().sample].items():
        target, part = ROOT / name, ROOT / f"{name}.part"
        if target.exists():
            print(f"have  {target.name}")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        print(f"fetch {target.name} …", end="", flush=True)
        urllib.request.urlretrieve(url, part)
        if part.read_bytes()[:7] == b"version":  # a Git LFS pointer, not the model
            part.unlink()
            raise SystemExit(f"\n{target.name}: the server sent a Git LFS pointer, not the file")
        part.rename(target)  # only a complete download gets the name
        print(f" {target.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
