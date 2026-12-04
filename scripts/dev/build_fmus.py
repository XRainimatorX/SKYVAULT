"""Rebuild data/fmu/<model>.fmu from data/fmu/src/<model>.py with pythonfmu.

    python3 scripts/dev/build_fmus.py

Phase 24: the FMUs are committed (running them needs only FMPy); this is how
they were made. pythonfmu stamps a new GUID on every build, so a rebuilt FMU
has a new sha256 and every result that cites it changes its provenance.
"""

import subprocess  # nosec B404 - runs the pythonfmu command line
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FMU_DIR = REPO_ROOT / "data" / "fmu"


def main() -> int:
    for source in sorted((FMU_DIR / "src").glob("*.py")):
        subprocess.run(  # nosec B603
            [
                sys.executable,
                "-m",
                "pythonfmu",
                "build",
                "-f",
                str(source),
                "-d",
                str(FMU_DIR),
            ],
            check=True,
        )
        print("built", (FMU_DIR / f"{source.stem}.fmu").relative_to(REPO_ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
