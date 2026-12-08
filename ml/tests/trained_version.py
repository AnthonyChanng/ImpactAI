"""A model version trained once per test session on the artificial dataset. Not match data.

The root conftest registers this module as a plugin, so the `trained` fixture is one object
for the ML tests and for the API tests that import and serve the version.
"""

import hashlib
import json
import os
from types import SimpleNamespace

import pytest

from ml import train
from ml.preprocessing.dataset import FRAMES, load_frames
from ml.preprocessing.vct_build import build, write
from ml.tests.vct_dataset import model_dataset


def build_and_select(root, **changes):
    """Write the artificial dataset under `root`, build it, and run the development step."""
    normalized, selection = root / "normalized", root / "selection.json"
    report = write(*build(model_dataset(root / "vct", **changes).write()), normalized)
    train.main(["--data-dir", str(normalized), "--selection", str(selection), "--development"])
    return normalized, selection, report


def forced_version(trained, artifacts, round_name, player_name):
    """A version directory for two named candidates, written by the release code without the
    selection step. It checks that whichever candidate wins can be released; it is no release.

    Feature files go under the working directory, so call it from a temporary one.
    """
    frames, report = load_frames(trained.normalized)
    development = {
        name: frames[name][frames[name].Split != "test"].reset_index(drop=True) for name in FRAMES
    }
    state = train.develop(development)
    for task, name in (("round", round_name), ("player", player_name)):
        models, _, temperature, result = state[task]
        result["selected"] = name
        state[task] = (models, name, temperature, result)
    version = "v1-" + hashlib.sha256(f"{round_name} {player_name}".encode()).hexdigest()[:12]
    out = artifacts / version
    out.mkdir(parents=True)
    record = json.loads(trained.selection.read_text())
    train.train_candidate(frames, report, state, record, version, out, record["environment"])
    train.write_manifest(out, version, report, trained.selection.read_bytes())
    return out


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
