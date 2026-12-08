"""Exercise the real release commands and API with a tiny, artificial match archive."""

import json
import os
import sys
from uuid import uuid4

import pandas as pd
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
from backend.app.models import ModelVersion, PlayerSummary, RoundPrediction
from ml import train
from ml.preprocessing.audit import FILES, STATS
from scripts import import_data


def write_matches(directory):
    directory.mkdir()
    games, players, rounds = [], [], []
    for game in range(16):
        common = dict(
            GameID=game + 1,
            MatchID=game + 1,
            Map="Ascent",
            Patch="fixture",
            Date=f"2020-01-{game + 1:02}",
            Split="train" if game < 8 else "validation" if game < 12 else "test",
        )
        winner = 1 + game % 2
        scores = [0, 0]
        for number in range(1, 22):
            side = winner if number % 2 or number > 17 else 3 - winner
            rounds.append(
                dict(
                    common,
                    RoundNumber=number,
                    Team1_PreScore=scores[0],
                    Team2_PreScore=scores[1],
                    Team1_Side="attack" if number <= 12 else "defend",
                    Team1_RoundWon=int(side == 1),
                    RoundWinnerSide=side,
                    Team1_PostScore_DO_NOT_TRAIN=scores[0] + int(side == 1),
                    Team2_PostScore_DO_NOT_TRAIN=scores[1] + int(side == 2),
                    WinType_POST_ROUND="elimination",
                )
            )
            scores[side - 1] += 1
        games.append(
            dict(
                common,
                Team1ID=1,
                Team2ID=2,
                Team1="One",
                Team2="Two",
                EventName="Fixture",
                Team1_FirstSide="attack",
                Team2_FirstSide="defend",
                Team1_Rounds=scores[0],
                Team2_Rounds=scores[1],
                GameWinnerSide=winner,
                NumRounds=21,
            )
        )
        for i in range(10):
            team = 1 + i // 5
            stats = {field: (game + i + j) % 5 for j, field in enumerate(STATS)}
            stats.update(
                Kills=12 + i + 8 * (team == winner),
                Deaths=10 + i % 3,
                ADR=100 + i * 5 + 50 * (team == winner),
                HS_Percent=0.2,
            )
            players.append(
                dict(
                    common,
                    PlayerID=i + 1,
                    PlayerName=f"Fixture {i}",
                    TeamSide=team,
                    TeamAbbreviation=str(team),
                    Agent="jett",
                    TeamWon=int(team == winner),
                    NumRounds=21,
                    KAST_Percent=0.7,
                    **stats,
                )
            )
    for kind, records in zip(FILES, (games, players, rounds), strict=True):
        pd.DataFrame(records).to_csv(directory / FILES[kind], index=False)
    quality = {
        "output_counts": {
            "games": 16,
            "distinct_matches": 16,
            "player_game_rows": 160,
            "rounds": 336,
        },
        "limitations": ["Artificial release fixture"],
    }
    (directory / "quality_report.json").write_text(json.dumps(quality))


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


def assert_serving(version):
    with TestClient(app) as api:  # Start a fresh lifespan and load the pointer from disk.
        ready = api.get("/ready")
        assert ready.status_code == 200, ready.text
        assert ready.json()["meta"]["model_version"] == version
        assert ready.json()["data"]["counts"]["round_predictions"] == 336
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


@pytest.mark.xfail(
    strict=True,
    raises=ValueError,
    reason="Stage 4: ml.train still reads the old three-CSV layout. There is no build of that "
    "layout to import as observations, and its artifacts carry no source_revision, so the "
    "importer refuses them. scripts/tests/test_import_data.py covers import, repair, "
    "activation and player totals on the new shape until training is ported.",
)
def test_train_import_restart_and_rollback(tmp_path, monkeypatch, release_engine):
    monkeypatch.chdir(tmp_path)
    source, artifacts = tmp_path / "source", tmp_path / "artifacts"
    monkeypatch.setattr(settings, "data_dir", source)
    monkeypatch.setattr(settings, "artifact_dir", artifacts)
    write_matches(source)

    def train_one():
        monkeypatch.setattr(
            sys, "argv", ["ml.train", "--data-dir", str(source), "--output", str(artifacts)]
        )
        before = set(artifacts.glob("v1-*"))
        train.main()
        (new,) = set(artifacts.glob("v1-*")) - before
        return new.name

    def run_import(*args):
        monkeypatch.setattr(sys, "argv", ["scripts.import_data", *args])
        import_data.main()

    first = train_one()
    pointer = artifacts / "current.json"
    run_import("--version", first)
    assert not pointer.exists()
    run_import("--version", first, "--activate")
    run_import()  # Existing no-argument workflow can repair or repeat the active import.
    assert_serving(first)

    with release_engine.begin() as db:  # A database imported before player summaries existed.
        db.execute(delete(PlayerSummary))
    with monkeypatch.context() as patch:
        patch.setattr(import_data, "import_rows", lambda *args: pytest.fail("Rows were complete"))
        run_import()
    assert_serving(first)

    quality_file = source / "quality_report.json"
    quality = json.loads(quality_file.read_text())
    quality["limitations"].append("Second fixture release")
    quality_file.write_text(json.dumps(quality))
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
