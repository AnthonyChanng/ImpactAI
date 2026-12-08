"""Where the `dataset`-marked tests find the real build and the model version trained on it.

Neither is in the repository. docs/development.md says how to make them: build data/normalized
from the VCT dataset, then train.
"""

import json
from pathlib import Path

import pytest

BUILD = Path("data/normalized")
ARTIFACTS = Path("ml/artifacts")


def trained_on(revision, config, artifacts=ARTIFACTS):
    """Directory of the newest model version trained on the build with this revision.

    The release pointer, current.json, is not asked: it names a version only once that version
    has been activated. Without such a version the test is skipped, or fails under
    --require-dataset.
    """
    trained = [
        directory
        for directory in artifacts.glob("v1-*")
        if (directory / "manifest.json").is_file()
        and json.loads((directory / "manifest.json").read_text()).get("source_revision") == revision
    ]
    if not trained:
        message = f"No model version in {artifacts} has been trained on build {revision[:12]}"
        if config.getoption("--require-dataset"):
            pytest.fail(message)
        pytest.skip(message)
    return max(trained, key=lambda directory: directory.stat().st_mtime)
