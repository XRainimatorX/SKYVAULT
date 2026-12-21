"""Download the registered open-weights models (Phase 26). Weights are not committed.

    python scripts/data/fetch_models.py [model_id ...]

Each file comes from the URL data/worldgen/models.json registers and is
checked against the registered sha256 before it is kept. The folder is
SKYVAULT_MODEL_DIR, or ~/.cache/skyvault/models (on Windows, macOS and
Linux alike). A file already present with the right sha256 is not fetched
again.
"""

import argparse
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from skyvault.worldgen.models import model_dir, registry, sha256_of  # noqa: E402


def fetch(entry: dict) -> Path:
    target = model_dir() / entry["source"]["file"]
    expected = entry["source"]["sha256"]
    if target.exists() and sha256_of(target) == expected:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    url = entry["source"]["url"]
    with (
        urllib.request.urlopen(url, timeout=600) as response,  # nosec B310
        partial.open("wb") as handle,
    ):
        shutil.copyfileobj(response, handle, 1 << 20)
    if sha256_of(partial) != expected:
        partial.unlink()
        raise SystemExit(
            f"{entry['model_id']}: downloaded file is not the registered one"
        )
    partial.replace(target)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("models", nargs="*")
    args = parser.parse_args()
    models = registry()
    for model_id in args.models or list(models):
        if model_id not in models:
            raise SystemExit(f"{model_id!r} is not registered")
        path = fetch(models[model_id])
        print(f"{model_id}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
