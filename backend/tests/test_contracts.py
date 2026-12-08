"""Tiny artificial database fixtures test constraints, never product analytics or ML quality."""

import os

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.main import app
from backend.app.models import (
    CoachingReport,
    Game,
    GamePlayer,
    ImpactPrediction,
    Match,
    ModelVersion,
    Player,
    PlayerSeasonSummary,
    PlayerSummary,
    Round,
    RoundPrediction,
    Stage,
    Team,
    Tournament,
)
from backend.app.repositories.analytics import (
    live_player_list_queries,
    player_list_queries,
    rebuild_player_summaries,
)
from backend.app.schemas import PlayerOut, RoundRequest

VERSION = "v1-contract-test"


@pytest.mark.parametrize(
    "path,status,message",
    [("/api/unknown", 404, "Not Found"), ("/api/analysis/coach", 405, "Method Not Allowed")],
)
def test_router_errors_use_the_api_envelope_and_preserve_headers(
    readiness_client, path, status, message
):
    client, _ = readiness_client
    response = client.get(path)
    assert response.status_code == status
    assert response.json() == {"error": {"message": message}}
    if status == 405:
        assert response.headers["allow"] == "POST"


@pytest.mark.parametrize(
    "url",
    [
        "/api/players?page=999999999999999999999999",
        "/api/matches?page=999999999999999999999999",
        "/api/players/1/matches?page=999999999999999999999999",
        "/api/players/999999999999999999999999",
        "/api/matches/999999999999999999999999",
        "/api/players/1/impact?game_id=999999999999999999999999",
    ],
)
def test_oversized_identifiers_and_pages_are_validation_errors(readiness_client, url):
    client, _ = readiness_client
    activate_contract_model()
    response = client.get(url)
    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Invalid request"


def test_oversized_coaching_identifiers_are_validation_errors(readiness_client):
    client, _ = readiness_client
    activate_contract_model()
    response = client.post("/api/analysis/coach", json={"game_id": 1, "player_id": 10**30})
    assert response.status_code == 422


@pytest.fixture(scope="module")
def contract_engine(tmp_path_factory):
    # CI optionally supplies a dedicated empty PostgreSQL database. Never target application data.
    url = (
        os.environ.get("TEST_DATABASE_URL")
        or f"sqlite:///{tmp_path_factory.mktemp('contracts') / 'test.db'}"
    )
    engine = create_engine(url)
    if engine.url.get_backend_name() != "sqlite" and engine.url.database != "impactai_test":
        raise ValueError("TEST_DATABASE_URL must use the dedicated impactai_test database")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(settings, "database_url", url)
        config = Config("alembic.ini")
        command.upgrade(config, "head")
        command.downgrade(config, "6d8c25a5c354")
        command.upgrade(config, "head")
        command.check(config)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def enforce_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    with engine.begin() as db:
        assert db.execute(select(Game.id)).first() is None, "Use an empty test database"
        db.execute(Tournament.__table__.insert(), dict(id=1, season=2021, name="test"))
        db.execute(Stage.__table__.insert(), dict(id=1, tournament_id=1, name="test"))
        db.execute(
            Match.__table__.insert(),
            dict(
                id=1,
                season=2021,
                tournament_id=1,
                stage_id=1,
                bracket_round="test",
                sequence=1,
                split="train",
            ),
        )
        db.execute(Team.__table__.insert(), [dict(id=i, name=f"test-{i}") for i in (1, 2)])
        db.execute(Player.__table__.insert(), [dict(id=i, name=f"test-{i}") for i in (1, 2)])
        for i in (1, 2):
            db.execute(
                Game.__table__.insert(),
                dict(
                    id=i,
                    match_id=1,
                    map="Ascent",
                    team1_id=1,
                    team2_id=2,
                    team1_name="test-1",
                    team2_name="test-2",
                    team1_score=13,
                    team2_score=0,
                    num_rounds=13,
                    winner_side=1,
                    outcome_reliable=True,
                    sequence=i,
                    map_number=i,
                    team1_first_side="attack",
                ),
            )
            db.execute(
                GamePlayer.__table__.insert(),
                dict(
                    game_id=i,
                    player_id=i,
                    team_id=1,
                    team_side=1,
                    agent="jett",
                    team_won=True,
                    kills=1,
                    deaths=1,
                    assists=1,
                    acs=1,
                    adr=1,
                    first_kills=0,
                    first_deaths=0,
                    stats={},
                ),
            )
            db.execute(
                Round.__table__.insert(),
                dict(
                    game_id=i,
                    number=i,
                    team1_pre_score=i - 1,
                    team2_pre_score=0,
                    team1_side="attack",
                    team1_won=True,
                    win_type="elim",
                ),
            )
        db.execute(ModelVersion.__table__.insert(), dict(id=VERSION, metrics={}, manifest={}))
        for i in (1, 2):
            db.execute(
                ImpactPrediction.__table__.insert(),
                dict(
                    game_id=i,
                    player_id=i,
                    version=VERSION,
                    score=50,
                    percentile=50,
                    association_probability=0.5,
                    detail={},
                ),
            )
            db.execute(
                RoundPrediction.__table__.insert(),
                dict(
                    game_id=i,
                    round_number=i,
                    version=VERSION,
                    probability=0.5,
                ),
            )
        rebuild_player_summaries(db, VERSION)
    yield engine
    engine.dispose()


@pytest.mark.parametrize(
    "model,values",
    [
        (
            ImpactPrediction,
            dict(
                game_id=1,
                player_id=2,
                version=VERSION,
                score=50,
                percentile=50,
                association_probability=0.5,
                detail={},
            ),
        ),
        (CoachingReport, dict(game_id=1, player_id=2, version=VERSION, report={})),
        (RoundPrediction, dict(game_id=1, round_number=2, version=VERSION, probability=0.5)),
    ],
)
def test_outputs_cannot_reference_unobserved_combinations(contract_engine, model, values):
    with pytest.raises(IntegrityError), contract_engine.begin() as db:
        db.execute(model.__table__.insert(), values)


@pytest.mark.parametrize(
    "model,field,value",
    [
        (ImpactPrediction, "score", -1),
        (ImpactPrediction, "score", 101),
        (ImpactPrediction, "percentile", 101),
        (ImpactPrediction, "association_probability", 1.1),
        (RoundPrediction, "probability", -0.1),
        (RoundPrediction, "probability", 1.1),
    ],
)
def test_invalid_derived_values_are_rejected(contract_engine, model, field, value):
    with pytest.raises(IntegrityError), contract_engine.begin() as db:
        db.execute(model.__table__.update().values({field: value}))


@pytest.fixture
def readiness_client(contract_engine, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "artifact_dir", tmp_path)
    with contract_engine.connect() as connection, connection.begin() as transaction:

        def override():
            with Session(connection) as session:
                yield session

        app.dependency_overrides[get_db] = override
        try:
            with TestClient(app) as client:
                yield client, connection
        finally:
            app.dependency_overrides.clear()
            if transaction.is_active:
                transaction.rollback()


def activate_contract_model():
    # A sentinel is sufficient for readiness; these tests never serve model predictions.
    app.state.bundle = {}
    app.state.version = VERSION
    app.state.audit = {"counts": {"games": 2, "players": 2, "rounds": 2}}


def test_health_and_readiness_distinguish_missing_models(readiness_client):
    client, _ = readiness_client
    assert client.get("/health").json()["data"] == {"status": "ok", "models_loaded": False}
    assert client.get("/ready").status_code == 503
    activate_contract_model()
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["data"]["counts"]["round_predictions"] == 2


@pytest.mark.parametrize("model", [ImpactPrediction, RoundPrediction])
def test_readiness_rejects_partial_predictions(readiness_client, model):
    client, connection = readiness_client
    activate_contract_model()
    connection.execute(delete(model).where(model.game_id == 1))
    assert client.get("/health").status_code == 200
    response = client.get("/ready")
    assert response.status_code == 503
    assert "Import incomplete" in response.json()["error"]["message"]


def test_readiness_rejects_wrong_active_version(readiness_client):
    client, _ = readiness_client
    activate_contract_model()
    app.state.version = "v1-unimported"
    assert client.get("/ready").status_code == 503


def test_existing_player_without_active_predictions_is_temporarily_unavailable(readiness_client):
    client, connection = readiness_client
    activate_contract_model()
    connection.execute(delete(ImpactPrediction).where(ImpactPrediction.player_id == 1))
    response = client.get("/api/players/1")
    assert response.status_code == 503
    assert "Player predictions are not imported" in response.json()["error"]["message"]
    assert client.get("/api/players/999").status_code == 404


@pytest.mark.parametrize(
    "scores,previous_win",
    [
        ((13, 1), 1),
        ((1, 13), 0),
        ((14, 12), 1),
        ((3, 0), 0),
        ((0, 3), 1),
        ((13, 12), 0),
        ((12, 13), 1),
        ((14, 13), 0),
    ],
)
def test_round_endpoint_rejects_impossible_history(readiness_client, scores, previous_win):
    client, _ = readiness_client
    activate_contract_model()
    response = client.post(
        "/api/analysis/round",
        json={
            "map": "Ascent",
            "round_number": sum(scores) + 1,
            "team1_pre_score": scores[0],
            "team2_pre_score": scores[1],
            "team1_side": "unknown",
            "previous_win": previous_win,
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Invalid request"


@pytest.mark.parametrize(
    "scores,previous_win",
    [
        ((0, 0), 0.5),
        ((12, 0), 1),
        ((12, 12), 0),
        ((13, 12), 1),
        ((12, 13), 0),
        ((13, 13), 1),
        ((14, 13), 1),
        ((49, 49), 0),
    ],
)
def test_round_history_allows_regulation_and_extended_overtime(scores, previous_win):
    request = RoundRequest(
        map="Ascent",
        round_number=sum(scores) + 1,
        team1_pre_score=scores[0],
        team2_pre_score=scores[1],
        team1_side="unknown",
        previous_win=previous_win,
    )
    assert request.round_number == sum(scores) + 1


def test_player_search_interprets_sql_wildcards_as_literal_text(readiness_client):
    client, connection = readiness_client
    activate_contract_model()
    connection.execute(Player.__table__.update().where(Player.id == 1).values(name="test_50%"))
    connection.execute(Player.__table__.update().where(Player.id == 2).values(name="testX500"))
    for query in ["_", "%", "TEST_50%"]:
        response = client.get("/api/players", params={"q": query})
        assert response.status_code == 200
        assert [row["id"] for row in response.json()["data"]] == [1]
    assert client.get("/api/players", params={"q": "test"}).json()["meta"]["total"] == 2


@pytest.mark.xfail(
    strict=True,
    raises=AttributeError,
    reason="Stage 3: GET /api/matches still filters by Match.event and orders by Match.date, "
    "which the VCT schema does not have. The event search moves to the tournament name.",
)
def test_event_search_interprets_sql_wildcards_as_literal_text(readiness_client):
    client, connection = readiness_client
    activate_contract_model()
    connection.execute(Tournament.__table__.update().values(name="Test_50% Cup"))
    for event_query in ["_", "%", "test_50%"]:
        assert (
            client.get("/api/matches", params={"event": event_query}).json()["meta"]["total"] == 2
        )
    for event_query in ["TestX", "Test_500", "Test%Cup"]:
        assert client.get("/api/matches", params={"event": event_query}).json()["data"] == []


def add_series(connection, match_id, season, tournament_id=1):
    connection.execute(
        Match.__table__.insert(),
        dict(
            id=match_id,
            season=season,
            tournament_id=tournament_id,
            stage_id=1,
            bracket_round="test",
            sequence=match_id,
            split="train",
        ),
    )


def add_player_game(connection, game_id, player_id, acs, match_id=1):
    """A map for one player. `acs=None` is a map whose scoreboard has no combat score or
    damage, as some maps of the dataset do."""
    connection.execute(
        Game.__table__.insert(),
        dict(
            id=game_id,
            match_id=match_id,
            map="Bind",
            team1_id=1,
            team2_id=2,
            team1_name="test-1",
            team2_name="test-2",
            team1_score=13,
            team2_score=7,
            num_rounds=20,
            winner_side=1,
            outcome_reliable=True,
            sequence=game_id,
            map_number=game_id,
            team1_first_side="attack",
        ),
    )
    connection.execute(
        GamePlayer.__table__.insert(),
        dict(
            game_id=game_id,
            player_id=player_id,
            team_id=1,
            team_side=1,
            agent="sova",
            team_won=True,
            kills=21,
            deaths=12,
            assists=4,
            acs=acs,
            adr=None if acs is None else acs / 2,
            first_kills=3,
            first_deaths=1,
            stats={},
        ),
    )
    connection.execute(
        ImpactPrediction.__table__.insert(),
        dict(
            game_id=game_id,
            player_id=player_id,
            version=VERSION,
            score=72.5,
            percentile=80,
            association_probability=0.7,
            detail={},
        ),
    )


@pytest.mark.parametrize(
    "params",
    [{}, {"q": "test"}, {"q": "test-1"}, {"page": 2, "page_size": 1}, {"page": 3, "page_size": 1}],
)
def test_unfiltered_player_listing_matches_live_aggregation(readiness_client, params):
    client, connection = readiness_client
    activate_contract_model()
    add_player_game(connection, 3, 2, acs=301.5)
    rebuild_player_summaries(connection, VERSION)
    page, size = params.get("page", 1), params.get("page_size", 20)
    total, rows = live_player_list_queries(VERSION, params.get("q"))
    live = connection.execute(rows.offset((page - 1) * size).limit(size)).mappings().all()

    response = client.get("/api/players", params=params)
    assert response.status_code == 200
    assert response.json()["meta"]["total"] == connection.scalar(total)
    assert response.json()["data"] == [PlayerOut.model_validate(dict(r)).model_dump() for r in live]
    assert len(response.json()["data"]) <= size


def test_player_listing_orders_by_games_and_honors_page_size(readiness_client):
    client, connection = readiness_client
    activate_contract_model()
    add_player_game(connection, 3, 2, acs=301.5)
    rebuild_player_summaries(connection, VERSION)
    listing = client.get("/api/players").json()
    assert [row["id"] for row in listing["data"]] == [2, 1]
    assert listing["data"][0]["games"] == 2
    assert listing["data"][0]["acs"] == pytest.approx((1 + 301.5) / 2)
    first = client.get("/api/players", params={"page_size": 1}).json()
    assert [row["id"] for row in first["data"]] == [2]
    assert first["meta"]["total"] == 2


@pytest.mark.parametrize(
    "summary,label",
    [
        (PlayerSummary, "player_summary_games"),
        (PlayerSeasonSummary, "player_season_summary_games"),
    ],
)
def test_readiness_rejects_missing_player_summaries(readiness_client, summary, label):
    client, connection = readiness_client
    activate_contract_model()
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["data"]["counts"][label] == 2
    connection.execute(delete(summary).where(summary.player_id == 1))
    assert client.get("/ready").status_code == 503


def test_migration_backfills_the_season_summaries_the_import_builds(contract_engine, monkeypatch):
    """A database imported before the table existed is ready after `alembic upgrade head`."""

    def summaries():
        table = PlayerSeasonSummary.__table__
        with contract_engine.connect() as connection:
            return connection.execute(select(table).order_by(table.c.season, table.c.rank)).all()

    built = summaries()
    assert [(row.season, row.player_id, row.rank, row.games) for row in built] == [
        (2021, 1, 1, 1),
        (2021, 2, 2, 1),
    ]
    url = contract_engine.url.render_as_string(hide_password=False)
    monkeypatch.setattr(settings, "database_url", url)
    config = Config("alembic.ini")
    command.downgrade(config, "e5b7c1d09a42")
    assert not inspect(contract_engine).has_table("player_season_summaries")
    command.upgrade(config, "head")
    assert summaries() == built


def two_seasons(connection):
    """2021: player 1 has one map, player 2 has two. 2022: only player 1 played, on a map with
    no combat score or damage."""
    add_player_game(connection, 3, 2, acs=301.5)
    add_series(connection, 2, season=2022)
    add_player_game(connection, 4, 1, acs=None, match_id=2)
    rebuild_player_summaries(connection, VERSION)


@pytest.mark.parametrize(
    "params",
    [
        {"season": 2021},
        {"season": 2022},
        {"season": 2021, "q": "test-1"},
        {"season": 2021, "page": 2, "page_size": 1},
        {"season": 2030},
    ],
)
def test_season_player_listing_matches_live_aggregation(readiness_client, params):
    client, connection = readiness_client
    activate_contract_model()
    two_seasons(connection)
    page, size = params.get("page", 1), params.get("page_size", 20)
    total, rows = live_player_list_queries(VERSION, params.get("q"), season=params["season"])
    live = connection.execute(rows.offset((page - 1) * size).limit(size)).mappings().all()

    response = client.get("/api/players", params=params)
    assert response.status_code == 200
    assert response.json()["meta"]["total"] == connection.scalar(total)
    assert response.json()["meta"]["season"] == params["season"]
    assert response.json()["data"] == [PlayerOut.model_validate(dict(r)).model_dump() for r in live]


def test_season_listing_holds_exactly_the_players_of_that_season(readiness_client):
    client, connection = readiness_client
    activate_contract_model()
    two_seasons(connection)

    def listing(**params):
        body = client.get("/api/players", params=params).json()
        assert body["meta"]["total"] == len(body["data"])
        return {row["id"]: row for row in body["data"]}, [row["id"] for row in body["data"]]

    rows, order = listing(season=2021)
    assert order == [2, 1]
    assert (rows[2]["games"], rows[1]["games"]) == (2, 1)
    rows, order = listing(season=2022)
    assert order == [1]
    # The only map of that season has no combat score: the average is absent, not zero.
    assert (rows[1]["games"], rows[1]["acs"], rows[1]["adr"]) == (1, None, None)
    assert rows[1]["kills"] == 21
    rows, order = listing()
    assert order == [1, 2]
    # All time, the average covers the one map that has the value.
    assert (rows[1]["games"], rows[1]["acs"]) == (2, 1)
    assert listing(season=2030) == ({}, [])
    assert client.get("/api/players", params={"season": "latest"}).status_code == 422
    assert client.get("/api/players", params={"season": 0}).status_code == 422


def test_season_listing_with_an_agent_filter_aggregates_live(readiness_client):
    client, connection = readiness_client
    activate_contract_model()
    two_seasons(connection)
    body = client.get("/api/players", params={"season": 2021, "agent": "sova"}).json()
    assert [(row["id"], row["games"]) for row in body["data"]] == [(2, 1)]
    body = client.get("/api/players", params={"season": 2022, "map": "Ascent"}).json()
    assert body["data"] == [] and body["meta"]["total"] == 0


@pytest.mark.parametrize(
    "season,index",
    [(None, "ix_player_summaries_rank"), (2021, "ix_player_season_summaries_rank")],
)
def test_default_player_page_reads_the_rank_index_not_player_records(
    readiness_client, season, index
):
    _, connection = readiness_client
    _, rows = player_list_queries(VERSION, season=season)
    sql = str(
        rows.limit(20).compile(dialect=connection.dialect, compile_kwargs={"literal_binds": True})
    )
    if connection.dialect.name == "postgresql":
        # Tiny fixture tables are cheapest to scan; this checks the index can serve the query.
        connection.exec_driver_sql("SET LOCAL enable_seqscan = off")
        plan = "\n".join(connection.exec_driver_sql(f"EXPLAIN {sql}").scalars())
    else:
        plan = "\n".join(row[-1] for row in connection.exec_driver_sql(f"EXPLAIN QUERY PLAN {sql}"))
    assert index in plan, plan
    assert "game_players" not in plan and "impact_predictions" not in plan, plan


def test_filtered_player_listing_keeps_live_aggregation():
    total, rows = player_list_queries(VERSION, agent="jett", map_name="Ascent")
    live_total, live_rows = live_player_list_queries(VERSION, agent="jett", map_name="Ascent")
    assert str(total) == str(live_total) and str(rows) == str(live_rows)
    assert "player_summaries" not in str(rows)
    _, rows = player_list_queries(VERSION, agent="jett", season=2021)
    assert "summaries" not in str(rows) and "matches.season" in str(rows)
