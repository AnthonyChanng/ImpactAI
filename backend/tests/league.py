"""A small artificial league in an in-memory database, for API behavior tests. Not match data.

Tests describe maps with `game()` and player rows with `played()`, then open `league_client`.
IDs are chosen by the test, so a test can give later maps lower IDs and show that an endpoint
orders by `sequence`, the order of play, and not by ID.
"""

from contextlib import contextmanager

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.main import app
from backend.app.models import (
    Base,
    Game,
    GamePlayer,
    ImpactPrediction,
    Match,
    ModelVersion,
    Player,
    Round,
    RoundPrediction,
    Stage,
    Team,
    Tournament,
)
from backend.app.repositories.analytics import rebuild_player_summaries
from ml.features.build import COMPONENTS

VERSION = "v1-league-test"
# The scoreboard inputs behind each component a record can lack.
INPUTS = {
    "Openings": ["FKPR", "FDPR"],
    "Damage": ["ADR"],
    "Objectives": ["ObjectiveRate"],
    "Clutches": ["ClutchRate"],
}


def impact_detail(game_id, player_id=1, z=-0.8, missing=(), score=50.0):
    """A prediction record in the shape ml.train writes. A missing component is left out of
    `components` and named in `missing_components`, as the real records do."""
    return {
        "game_id": game_id,
        "player_id": player_id,
        "model_version": VERSION,
        "score": score,
        "percentile": 50.0,
        "peer_count": 100,
        "peer_level": "agent_map",
        "exact_context_count": 40,
        "components": {
            name: {"z": z if name != "Combat" else 0.8, "value": 0.1, "peer_mean": 0.2}
            for name in COMPONENTS
            if name not in missing
        },
        "missing_components": [name for name in COMPONENTS if name in missing],
        "association_probability": 0.5,
        "missing_inputs": [column for name in missing for column in INPUTS.get(name, [])],
        "unseen_categories": [],
        "explanation": {
            "method": "test",
            "base_log_odds": 0.0,
            "raw_log_odds": 0.0,
            "temperature": 1.0,
            "top": [{"feature": "numeric__KPR", "contribution": 0.1}],
            "other_contribution": 0.0,
        },
    }


def played(player=1, agent="jett", side=1, score=50.0, z=-0.8, missing=(), **statistics):
    """One player's row on a map. Pass a statistic as None for a map that lacks it."""
    row = {"acs": 200.0, "adr": 130.0, "first_kills": 2.0, "first_deaths": 1.0, **statistics}
    return dict(player=player, agent=agent, side=side, score=score, z=z, missing=missing, **row)


def game(
    id,
    sequence,
    *,
    match=None,
    series_sequence=None,
    tournament=1,
    number=1,
    map="Ascent",
    round_name="Week 1",
    split="train",
    rows=None,
    rounds=(),
):
    """One map. `match` and `series_sequence` default to a one-map series of its own.
    `rounds` holds one dict of Round columns per round, for the tests that need rounds."""
    return dict(
        id=id,
        sequence=sequence,
        match=id if match is None else match,
        series_sequence=sequence if series_sequence is None else series_sequence,
        tournament=tournament,
        number=number,
        map=map,
        round_name=round_name,
        split=split,
        rows=[played()] if rows is None else rows,
        rounds=list(rounds),
    )


def seed(db, games, tournaments):
    db.add_all([Team(id=1, name="One"), Team(id=2, name="Two")])
    db.add(ModelVersion(id=VERSION, metrics={}, manifest={}))
    seasons = {}
    for tournament_id, season, name in tournaments:
        seasons[tournament_id] = season
        db.add(Tournament(id=tournament_id, season=season, name=name))
        db.add(Stage(id=tournament_id, tournament_id=tournament_id, name=f"Stage of {name}"))
    series, players = set(), set()
    for spec in games:
        if spec["match"] not in series:
            series.add(spec["match"])
            db.add(
                Match(
                    id=spec["match"],
                    season=seasons[spec["tournament"]],
                    tournament_id=spec["tournament"],
                    stage_id=spec["tournament"],
                    bracket_round=spec["round_name"],
                    sequence=spec["series_sequence"],
                    split=spec["split"],
                )
            )
        db.add(
            Game(
                id=spec["id"],
                match_id=spec["match"],
                map=spec["map"],
                team1_id=1,
                team2_id=2,
                team1_name="One",
                team2_name="Two",
                team1_score=13,
                team2_score=7,
                num_rounds=20,
                winner_side=1,
                outcome_reliable=True,
                sequence=spec["sequence"],
                map_number=spec["number"],
                team1_first_side="attack",
            )
        )
        for row in spec["rows"]:
            if row["player"] not in players:
                players.add(row["player"])
                db.add(Player(id=row["player"], name=f"Player {row['player']}"))
            db.add(
                GamePlayer(
                    game_id=spec["id"],
                    player_id=row["player"],
                    team_id=row["side"],
                    team_side=row["side"],
                    agent=row["agent"],
                    team_won=row["side"] == 1,
                    kills=15,
                    deaths=12,
                    assists=4,
                    acs=row["acs"],
                    adr=row["adr"],
                    first_kills=row["first_kills"],
                    first_deaths=row["first_deaths"],
                    stats={"PlayerName": f"Player {row['player']}", "HS_Percent": None},
                )
            )
            db.add(
                ImpactPrediction(
                    game_id=spec["id"],
                    player_id=row["player"],
                    version=VERSION,
                    score=row["score"],
                    percentile=50,
                    association_probability=0.5,
                    detail=impact_detail(
                        spec["id"], row["player"], row["z"], row["missing"], row["score"]
                    ),
                )
            )
        for number, columns in enumerate(spec["rounds"], start=1):
            values = dict(
                team1_pre_score=number - 1,
                team2_pre_score=0,
                team1_side="attack",
                team1_won=True,
                win_type="elim",
            )
            db.add(Round(game_id=spec["id"], number=number, **{**values, **columns}))
            db.add(
                RoundPrediction(
                    game_id=spec["id"], round_number=number, version=VERSION, probability=0.6
                )
            )
    db.flush()
    rebuild_player_summaries(db.connection(), VERSION)
    db.commit()


@contextmanager
def league_client(tmp_path, monkeypatch, games, tournaments=((1, 2021, "Test Cup"),)):
    """The API over a league of `games`, with a model version active but no model loaded."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed(db, games, tournaments)
    monkeypatch.setattr(settings, "artifact_dir", tmp_path)
    monkeypatch.setattr(settings, "peer_interval_dir", tmp_path / "missing")

    def override():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            app.state.bundle = {}
            app.state.version = VERSION
            yield client, engine
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
