"""The API loads a model version from the files it reads, without the predictions.

Training and the importer keep the full check (ml.models.inference.load_bundle). These tests
cover the serving loader, the export command a host's files come from, and the exported
version committed in deploy/model.
"""

import hashlib
import json
from pathlib import Path

import joblib
import pytest

from backend.app.services.artifacts import SERVING_FILES, load_serving_bundle
from ml.models.inference import load_bundle
from scripts import export_serving_model

PREDICTIONS = ("player-predictions.jsonl", "round-predictions.parquet")
DEPLOYED = Path(__file__).resolve().parents[2] / "deploy" / "model"


@pytest.fixture
def version(tmp_path):
    directory = tmp_path / "v1-test"
    directory.mkdir()
    joblib.dump({"version": directory.name}, directory / "bundle.joblib")
    for name in ("metrics.json", "audit.json", "feature-schema.json", *PREDICTIONS):
        (directory / name).write_text("{}")
    manifest = {
        "version": directory.name,
        "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()},
    }
    (directory / "manifest.json").write_text(json.dumps(manifest))
    return directory, manifest


def test_a_version_loads_without_its_prediction_files(version):
    directory, manifest = version
    for name in PREDICTIONS:
        (directory / name).unlink()
    bundle, loaded = load_serving_bundle(directory)
    assert bundle == {"version": directory.name}
    assert loaded == manifest
    # The importer's check still needs every file.
    with pytest.raises(FileNotFoundError):
        load_bundle(directory)


def test_the_serving_check_does_not_read_the_predictions(version):
    directory, _ = version
    (directory / PREDICTIONS[0]).write_text("changed after training")
    load_serving_bundle(directory)
    with pytest.raises(ValueError, match="checksum mismatch"):
        load_bundle(directory)


@pytest.mark.parametrize(
    "failure",
    ["changed_bundle", "changed_metrics", "changed_schema", "missing_checksum", "version", "path"],
)
def test_a_bad_version_is_rejected_before_anything_is_deserialized(version, monkeypatch, failure):
    directory, manifest = version
    if failure == "changed_bundle":
        joblib.dump({"version": directory.name, "extra": 1}, directory / "bundle.joblib")
    elif failure == "changed_metrics":
        (directory / "metrics.json").write_text('{"round": {}}')
    elif failure == "changed_schema":
        (directory / "feature-schema.json").write_text('{"seed": 1}')
    elif failure == "missing_checksum":
        del manifest["sha256"]["audit.json"]
    elif failure == "version":
        manifest["version"] = "v1-another"
    else:
        manifest["sha256"]["../outside"] = "0" * 64
    (directory / "manifest.json").write_text(json.dumps(manifest))

    def must_not_deserialize(*args, **kwargs):
        pytest.fail("Deserialization must follow the manifest checks")

    monkeypatch.setattr(joblib, "load", must_not_deserialize)
    with pytest.raises(ValueError):
        load_serving_bundle(directory)


def test_the_bundle_must_name_the_version_of_its_manifest(version, monkeypatch):
    directory, _ = version
    monkeypatch.setattr(joblib, "load", lambda _: {"version": "v1-another"})
    with pytest.raises(ValueError, match="bundle version"):
        load_serving_bundle(directory)


def test_export_writes_a_complete_artifact_directory_without_predictions(trained, tmp_path):
    output = tmp_path / "model"
    destination = export_serving_model.export(trained.artifacts, trained.version, output)
    assert destination == output / trained.version
    assert sorted(p.name for p in destination.iterdir()) == sorted(
        [*SERVING_FILES, "manifest.json"]
    )
    assert json.loads((output / "current.json").read_text()) == {"version": trained.version}
    # The manifest is the trained one, byte for byte: the importer stores it, and a host and a
    # database must agree on it.
    assert (destination / "manifest.json").read_bytes() == (
        trained.directory / "manifest.json"
    ).read_bytes()
    bundle, _ = load_serving_bundle(destination)
    assert bundle["version"] == trained.version


def test_export_refuses_a_version_whose_files_changed(version, tmp_path):
    directory, _ = version
    (directory / "metrics.json").write_text('{"changed": true}')
    with pytest.raises(ValueError, match="checksum mismatch"):
        export_serving_model.export(directory.parent, directory.name, tmp_path / "model")
    assert not (tmp_path / "model").exists()


def test_the_committed_deploy_model_is_complete_and_loads():
    pointer = json.loads((DEPLOYED / "current.json").read_text())
    directory = DEPLOYED / pointer["version"]
    assert [p.name for p in DEPLOYED.iterdir() if p.is_dir()] == [pointer["version"]]
    assert sorted(p.name for p in directory.iterdir()) == sorted([*SERVING_FILES, "manifest.json"])
    bundle, manifest = load_serving_bundle(directory)
    assert bundle["version"] == manifest["version"] == pointer["version"]
