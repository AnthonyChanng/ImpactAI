"""Export the files the API needs to serve one model version.

    python -m scripts.export_serving_model --version v1-4755c6c4a49d --output deploy/model

Writes <output>/<version>/ with the model bundle, its metrics, audit and feature schema and the
manifest, and <output>/current.json naming the version. That directory is a complete
ARTIFACT_DIR for the API. The prediction files are left behind: the importer loads them into
the database and the API never reads them.
"""

import argparse
import json
import shutil
from pathlib import Path

from backend.app.services.artifacts import SERVING_FILES, load_serving_bundle
from ml.models.inference import artifact_directory


def export(artifacts: Path, version: str, output: Path):
    """Copy the serving files of `version` to `output` and point `output/current.json` at it."""
    source = artifact_directory(artifacts, version)
    load_serving_bundle(source)
    destination = artifact_directory(output, version)
    destination.mkdir(parents=True, exist_ok=True)
    for name in (*SERVING_FILES, "manifest.json"):
        shutil.copyfile(source / name, destination / name)
    # The copy is what a host will load, so it is checked the way the host checks it.
    load_serving_bundle(destination)
    (output / "current.json").write_text(json.dumps({"version": version}) + "\n")
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", required=True, help="The model version to export.")
    parser.add_argument("--artifacts", type=Path, default=Path("ml/artifacts"))
    parser.add_argument("--output", type=Path, default=Path("deploy/model"))
    args = parser.parse_args(argv)
    destination = export(args.artifacts, args.version, args.output)
    size = sum(path.stat().st_size for path in destination.iterdir())
    print(f"Exported {args.version} to {destination}: {size} bytes")
    others = sorted(
        path.name for path in args.output.iterdir() if path.is_dir() and path.name != args.version
    )
    if others:
        print("Other versions still in the directory: " + ", ".join(others))


if __name__ == "__main__":
    main()
