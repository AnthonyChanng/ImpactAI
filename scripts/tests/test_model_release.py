"""Exercise the real release commands and API with a tiny, artificial match archive."""

import json
import os
import sys
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app.core.config import settings
from backend.app.core.database import create_database_engine, get_db
from backend.app.main import app
from backend.app.models import ModelVersion, PlayerSeasonSummary, PlayerSummary, RoundPrediction
from ml import train
from ml.preprocessing.vct_build import build, write
from ml.tests.vct_dataset import model_dataset
from scripts import import_data


@pytest.fixture
def release_engine(tmp_path, monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'release.db'}"
    admin = None
    if make_url(url).get_backend_name() == "postgresql":
        assert make_url(url).database == "impactai_test"
        schema = "release_" + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as connection:
            connection.execute(CreateSchema(schema))
        url = (
            make_url(url)
            .update_query_dict({"options": f"-csearch_path={schema}"})
            .render_as_string(hide_password=False)
        )
    engine = create_database_engine(url)
    try:
        monkeypatch.setattr(settings, "database_url", url)
        command.upgrade(Config("alembic.ini"), "head")
        monkeypatch.setattr(import_data, "engine", engine)

        def session():
            with Session(engine) as db:
                yield db

        monkeypatch.setitem(app.dependency_overrides, get_db, session)
        yield engine
    finally:
        engine.dispose()
        if admin is not None:
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
            admin.dispose()


def check_serving(version, rounds):
    with TestClient(app) as api:  # Start a fresh lifespan and load the pointer from disk.
        ready = api.get("/ready")
        assert ready.status_code == 200, ready.text
        assert ready.json()["meta"]["model_version"] == version
        assert ready.json()["data"]["counts"]["round_predictions"] == rounds
        players = api.get("/api/players")
        assert players.status_code == 200, players.text
        assert players.json()["data"]
        response = api.post(
            "/api/analysis/round",
            json=dict(
                map="Ascent",
                round_number=1,
                team1_pre_score=0,
                team2_pre_score=0,
                team1_side="attack",
                previous_win=0.5,
            ),
        )
        assert response.status_code == 200, response.text
        prediction = response.json()
        assert prediction["meta"]["model_version"] == version
        assert 0 < prediction["data"]["team1_probability"] < 1


def test_train_import_restart_and_rollback(tmp_path, monkeypatch, release_engine):
    monkeypatch.chdir(tmp_path)
    normalized, artifacts = tmp_path / "normalized", tmp_path / "artifacts"
    selection = tmp_path / "selection.json"
    monkeypatch.setattr(settings, "artifact_dir", artifacts)
    report = write(*build(model_dataset(tmp_path / "vct").write()), normalized)
    rounds = report["rows"]["rounds"]
    paths = ["--data-dir", str(normalized), "--selection", str(selection)]

    def train_one():
        before = set(artifacts.glob("v1-*"))
        train.main([*paths, "--output", str(artifacts)])
        (new,) = set(artifacts.glob("v1-*")) - before
        return new.name

    def run_import(*args):
        monkeypatch.setattr(sys, "argv", ["scripts.import_data", *args])
        import_data.main()

    def assert_serving(version):
        check_serving(version, rounds)

    run_import("--observations", str(normalized))
    # Nothing can be trained for release before the choices are on record.
    with pytest.raises(SystemExit, match="No selection record"):
        train.main([*paths, "--output", str(artifacts)])
    train.main([*paths, "--development"])
    assert not artifacts.exists()
    first = train_one()
    pointer = artifacts / "current.json"
    run_import("--version", first)
    assert not pointer.exists()
    run_import("--version", first, "--activate")
    run_import()  # Existing no-argument workflow can repair or repeat the active import.
    assert_serving(first)

    with release_engine.begin() as db:  # A database imported before player summaries existed.
        db.execute(delete(PlayerSummary))
        db.execute(delete(PlayerSeasonSummary))
    with monkeypatch.context() as patch:
        patch.setattr(
            import_data, "import_predictions", lambda *args: pytest.fail("Rows were complete")
        )
        run_import()
    assert_serving(first)

    # A new selection record is a new release, even when it chooses the same models.
    record = json.loads(selection.read_text())
    record["note"] = "Second fixture release"
    selection.write_text(json.dumps(record))
    second = train_one()
    assert json.loads(pointer.read_text())["version"] == first
    original = import_data.upsert

    def interrupt(conn, model, records):
        if model is RoundPrediction:
            raise InterruptedError("Interrupted after player predictions")
        original(conn, model, records)

    with monkeypatch.context() as patch:
        patch.setattr(import_data, "upsert", interrupt)
        with pytest.raises(InterruptedError):
            run_import("--version", second, "--activate")
    assert_serving(first)

    def incomplete(conn, model, records):
        original(conn, model, records[:-1] if model is RoundPrediction else records)

    with monkeypatch.context() as patch:
        patch.setattr(import_data, "upsert", incomplete)
        with pytest.raises(ValueError, match="import is incomplete"):
            run_import("--version", second, "--activate")
    with release_engine.connect() as db:
        assert db.scalars(select(ModelVersion.id)).all() == [first]
    assert_serving(first)

    with monkeypatch.context() as patch:

        def fail_replace(*args):
            raise OSError("Pointer write interrupted")

        patch.setattr(import_data.Path, "replace", fail_replace)
        with pytest.raises(OSError, match="Pointer write interrupted"):
            run_import("--version", second, "--activate")
    with release_engine.connect() as db:
        assert set(db.scalars(select(ModelVersion.id))) == {first, second}
    assert_serving(first)
    run_import("--version", second, "--activate")
    assert_serving(second)
    run_import("--version", first, "--activate")
    assert_serving(first)
