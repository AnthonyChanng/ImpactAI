"""A model version trained once per test session on the artificial dataset. Not match data."""

import json
import os
from types import SimpleNamespace

import pytest

from ml import train
from ml.preprocessing.vct_build import build, write
from ml.tests.vct_dataset import model_dataset


def build_and_select(root, **changes):
    """Write the artificial dataset under `root`, build it, and run the development step."""
    normalized, selection = root / "normalized", root / "selection.json"
    report = write(*build(model_dataset(root / "vct", **changes).write()), normalized)
    train.main(["--data-dir", str(normalized), "--selection", str(selection), "--development"])
    return normalized, selection, report


@pytest.fixture(scope="session")
def trained(tmp_path_factory):
    """Build, development step, then the run that writes the version directory."""
    root = tmp_path_factory.mktemp("trained")
    here = os.getcwd()
    os.chdir(root)  # Training writes its feature files under the working directory.
    try:
        normalized, selection, report = build_and_select(root)
        artifacts = root / "artifacts"
        existed_after_development = artifacts.exists()
        train.main(
            [
                "--data-dir",
                str(normalized),
                "--selection",
                str(selection),
                "--output",
                str(artifacts),
            ]
        )
    finally:
        os.chdir(here)
    (directory,) = artifacts.glob("v1-*")
    with (directory / "player-predictions.jsonl").open() as handle:
        records = [json.loads(line) for line in handle]
    return SimpleNamespace(
        root=root,
        normalized=normalized,
        selection=selection,
        artifacts=artifacts,
        directory=directory,
        version=directory.name,
        build=report,
        existed_after_development=existed_after_development,
        records=records,
        metrics=json.loads((directory / "metrics.json").read_text()),
        schema=json.loads((directory / "feature-schema.json").read_text()),
        manifest=json.loads((directory / "manifest.json").read_text()),
    )
