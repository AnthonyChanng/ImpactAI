"""Dataset-marked API tests serve one whole tournament of the real build.

The `real` fixture copies the tournament of game GAME from data/normalized into a temporary
SQLite database, with the predictions the newest model version trained on that build made for
it, and starts the application on them. Nothing else on disk is read or written: not a local
database file and not the release pointer ml/artifacts/current.json.
"""

import json
import os

# The application module builds an engine when it is imported. Every test gives requests its
# own database, so that engine is never used; in memory, it cannot create or open a file.
os.environ.setdefault("DATABASE_URL", "sqlite://")

from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.database import create_database_engine, get_db
from backend.app.main import app
from backend.app.models import Base, ImpactPrediction, ModelVersion, RoundPrediction
from backend.app.repositories.analytics import rebuild_player_summaries
from ml.preprocessing.vct_build import load
from ml.tests.real_build import BUILD, trained_on
from scripts.import_data import OBSERVATIONS, clean_records, observation_records, upsert

# The map bench/endpoints.toml measures: 48 rounds, the most in the build, half of them
# overtime. PLAYER is the one of its ten players the benchmark asks a coaching report for.
GAME = 207219
PLAYER = 1139


def one_tournament(tables, game_id):
    """The build's tables, cut down to the tournament this map was played in."""
    games, matches = tables["games"], tables["matches"]
    series_id = games.loc[games.GameID == game_id, "MatchID"].item()
    tournament = matches.loc[matches.MatchID == series_id, "TournamentID"].item()
    series = matches[matches.TournamentID == tournament]
    maps = games[games.MatchID.isin(series.MatchID)]
    board = tables["game_players"]
    board = board[board.GameID.isin(maps.GameID)]

    def rows(name, column, values):
        return tables[name][tables[name][column].isin(values)]

    return {
        "tournaments": rows("tournaments", "TournamentID", [tournament]),
        "stages": rows("stages", "StageID", series.StageID),
        "matches": series,
        "teams": rows("teams", "TeamID", set(maps.Team1ID) | set(maps.Team2ID)),
        "players": rows("players", "PlayerID", board.PlayerID),
        "games": maps,
        "game_players": board,
        "rounds": rows("rounds", "GameID", maps.GameID),
    }


def predictions_for(directory, version, game_ids):
    """The version's player and round predictions for these maps, as database rows."""
    players = []
    with (directory / "player-predictions.jsonl").open() as handle:
        for line in handle:
            item = json.loads(line)
            if item["game_id"] in game_ids:
                assert item["model_version"] == version
                players.append(
                    {
                        "game_id": item["game_id"],
                        "player_id": item["player_id"],
                        "version": version,
                        "score": item["score"],
                        "percentile": item["percentile"],
                        "association_probability": item["association_probability"],
                        "detail": item,
                    }
                )
    rounds = pd.read_parquet(directory / "round-predictions.parquet")
    rounds = rounds[rounds.game_id.isin(game_ids)]
    return players, [{**row, "version": version} for row in clean_records(rounds)]


@pytest.fixture(scope="module")
def real(request, tmp_path_factory):
    root = tmp_path_factory.mktemp("real")
    tables, report = load(BUILD)
    directory = trained_on(report["revision"], request.config).resolve()
    version = directory.name
    tables = one_tournament(tables, GAME)
    game_ids = set(tables["games"].GameID)
    players, rounds = predictions_for(directory, version, game_ids)
    assert len(players) == len(tables["game_players"]) and len(rounds) == len(tables["rounds"])

    engine = create_database_engine(f"sqlite:///{root / 'real.db'}")
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        for name, records in observation_records(tables).items():
            upsert(connection, OBSERVATIONS[name], records)
        record = {
            "id": version,
            "metrics": json.loads((directory / "metrics.json").read_text()),
            "manifest": json.loads((directory / "manifest.json").read_text()),
        }
        upsert(connection, ModelVersion, [record])
        upsert(connection, ImpactPrediction, players)
        upsert(connection, RoundPrediction, rounds)
        rebuild_player_summaries(connection, version)

    # A scratch artifact directory: its own pointer, and a link to the trained version.
    artifacts = root / "artifacts"
    artifacts.mkdir()
    (artifacts / version).symlink_to(directory, target_is_directory=True)
    (artifacts / "current.json").write_text(json.dumps({"version": version}))

    def session():
        with Session(engine) as db:
            yield db

    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(settings, "artifact_dir", artifacts)
            patch.setitem(app.dependency_overrides, get_db, session)
            with TestClient(app) as client:
                yield SimpleNamespace(
                    client=client,
                    version=version,
                    revision=report["revision"],
                    tables=tables,
                    games=tables["games"].sort_values("Sequence"),
                    board=tables["game_players"],
                )
    finally:
        engine.dispose()
