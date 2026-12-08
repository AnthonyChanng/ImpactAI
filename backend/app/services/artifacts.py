"""Load a model version for serving: verify and read only the files the API uses.

The importer and training verify every file of a version with ml.models.inference.load_bundle,
including the predictions, which are hundreds of megabytes. The API never reads the
predictions: they are in the database. A host that runs only the API therefore needs, and gets,
only the files named here.
"""

import hashlib
import json
from pathlib import Path

import joblib

# The model bundle, the two reports the API reads at start, and the description of the
# bundle's inputs. Everything else in a version directory is for the importer.
SERVING_FILES = ("bundle.joblib", "metrics.json", "audit.json", "feature-schema.json")


def load_serving_bundle(directory: Path):
    """(bundle, manifest) of the version in `directory`, after checking the serving files.

    Only load locally trained, trusted artifacts: Joblib can run code. The hashes detect a
    corrupted or swapped file, not a manifest rewritten to match it.
    """
    manifest = json.loads((directory / "manifest.json").read_text())
    hashes = manifest.get("sha256", {})
    if not isinstance(hashes, dict) or not set(SERVING_FILES).issubset(hashes):
        raise ValueError("Artifact checksums missing required files")
    if manifest.get("version") != directory.name:
        raise ValueError("Artifact version does not match directory")
    # Every name the manifest lists must be a plain file name, whether or not it is read here.
    for name in hashes:
        if not isinstance(name, str) or Path(name).name != name or name in {".", ".."}:
            raise ValueError("Unsafe artifact path")
    for name in SERVING_FILES:
        with (directory / name).open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        if digest != hashes[name]:
            raise ValueError(f"Artifact checksum mismatch: {name}")
    bundle = joblib.load(directory / "bundle.joblib")
    if not isinstance(bundle, dict) or bundle.get("version") != manifest["version"]:
        raise ValueError("Model bundle version does not match manifest")
    return bundle, manifest
