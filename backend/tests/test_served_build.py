"""The whole path on the artificial dataset: build, migrate, import, activate, serve.

The model version is the one the test session trains (ml/tests/trained_version.py). It is
imported by the real importer into SQLite, or into PostgreSQL in CI, and served through the
real application start-up, so every endpoint runs its real queries on both databases.
Expected values are read from the build's own tables, not written down here.
"""

import hashlib
import json
import os
from types import SimpleNamespace
from uuid import uuid4

import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app.core.config import settings
from backend.app.core.database import create_database_engine, get_db
from backend.app.main import app
from backend.app.models import CoachingReport, PlayerSeasonSummary
from backend.app.repositories.analytics import live_player_list_queries
from backend.app.schemas import PlayerOut
from ml.features.build import COMPONENTS, ECONOMY_VALUES
from scripts import import_data

ECONOMY_OUT = [
    "team1_loadout_value",
    "team2_loadout_value",
    "team1_remaining_credits",
    "team2_remaining_credits",
    "team1_buy_class",
    "team2_buy_class",
]
ECONOMY_IN = dict(
    team1_loadout_value=21000,
    team2_loadout_value=4000,
    team1_remaining_credits=2100,
    team2_remaining_credits=400,
)


@pytest.fixture(scope="module")
def served(trained, tmp_path_factory):
    root = tmp_path_factory.mktemp("served")
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{root / 'served.db'}"
    admin = schema = None
    if make_url(url).get_backend_name() == "postgresql":
        assert make_url(url).database == "impactai_test"
        schema = "served_" + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as connection:
            connection.execute(CreateSchema(schema))
        url = (
            make_url(url)
            .update_query_dict({"options": f"-csearch_path={schema}"})
            .render_as_string(hide_password=False)
        )
    # A scratch artifact directory: its own pointer, and a link to the trained version.
    artifacts = root / "artifacts"
    artifacts.mkdir()
    (artifacts / trained.version).symlink_to(trained.directory, target_is_directory=True)
    engine = create_database_engine(url)

    def session():
        with Session(engine) as db:
            yield db

    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(settings, "database_url", url)
            patch.setattr(settings, "artifact_dir", artifacts)
            patch.setattr(settings, "peer_interval_dir", root / "research")
            patch.setattr(import_data, "engine", engine)
            command.upgrade(Config("alembic.ini"), "head")
            import_data.import_observations(trained.normalized)
            import_data.import_version(trained.version, activate=True)
            assert not (trained.artifacts / "current.json").exists()
            patch.setitem(app.dependency_overrides, get_db, session)
            tables, _ = import_data.load(trained.normalized)
            with TestClient(app) as client:
                yield SimpleNamespace(
                    client=client,
                    engine=engine,
                    version=trained.version,
                    revision=trained.build["revision"],
                    tables=tables,
                    games=tables["games"].sort_values("Sequence"),
                    research=root / "research",
                )
    finally:
        engine.dispose()
        if admin is not None:
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
            admin.dispose()


def get(served, url, **params):
    response = served.client.get(url, params=params or None)
    assert response.status_code == 200, response.text
    return response.json()


def game_where(served, **columns):
    """The first map in order of play whose build row has these values."""
    games = served.games.merge(served.tables["matches"], on="MatchID", suffixes=("", "_series"))
    for name, value in columns.items():
        games = games[games[name] == value]
    return games.iloc[0]


def player_named(served, name):
    players = served.tables["players"]
    return int(players[players.PlayerName == name].PlayerID.iloc[0])


def test_the_imported_version_is_ready_and_names_its_seasons(served):
    ready = get(served, "/ready")
    rows = {name: len(table) for name, table in served.tables.items()}
    assert ready["data"]["counts"] == {
        "games": rows["games"],
        "player_records": rows["game_players"],
        "rounds": rows["rounds"],
        "impact_predictions": rows["game_players"],
        "round_predictions": rows["rounds"],
        "player_summary_games": rows["game_players"],
        "player_season_summary_games": rows["game_players"],
    }
    assert ready["meta"]["model_version"] == served.version
    assert ready["meta"]["coverage"] == "VCT professional matches, seasons 2022–2026"


def test_every_read_endpoint_answers(served):
    game_id = int(served.games.GameID.iloc[0])
    player_id = player_named(served, "Alpha 2")
    urls = [
        "/health",
        "/ready",
        "/api/overview",
        "/api/matches",
        "/api/tournaments",
        f"/api/matches/{game_id}",
        f"/api/matches/{game_id}/players",
        f"/api/matches/{game_id}/rounds",
        "/api/players",
        "/api/players?season=2024",
        f"/api/players/{player_id}",
        f"/api/players/{player_id}/matches",
        f"/api/players/{player_id}/impact",
        f"/api/players/{player_id}/peer-ranges?game_id={game_id}",
        f"/api/players/{player_id}/trends",
        "/api/agents",
        "/api/models",
        "/api/models/metrics",
        "/api/analysis/global-features",
    ]
    for url in urls:
        body = get(served, url)
        assert body["data"], url
        assert body["meta"]["model_version"] == served.version


def test_matches_follow_the_build_order_and_its_seasons_and_tournaments(served):
    matches = served.tables["matches"].set_index("MatchID")
    listed = get(served, "/api/matches", page_size=100)
    assert [row["id"] for row in listed["data"]] == served.games.GameID.tolist()[::-1]
    assert listed["meta"]["total"] == len(served.games)
    for row in listed["data"]:
        series = matches.loc[row["match_id"]]
        assert (row["season"], row["tournament_id"], row["round_name"], row["split"]) == (
            series.Season,
            series.TournamentID,
            series.MatchType,
            series.Split,
        )
        assert (row["series_sequence"], row["tournament_name"], row["stage"]) == (
            series.Sequence,
            "Cup",
            "Group Stage",
        )
    for season, group in served.tables["matches"].groupby("Season"):
        expected = served.games[served.games.MatchID.isin(group.MatchID)].GameID.tolist()[::-1]
        by_season = get(served, "/api/matches", season=int(season))
        assert [row["id"] for row in by_season["data"]] == expected
        by_tournament = get(served, "/api/matches", tournament_id=int(group.TournamentID.iloc[0]))
        assert by_tournament["data"] == by_season["data"]
        assert by_season["meta"]["total"] == len(expected)
    assert get(served, "/api/matches", tournament="cup")["meta"]["total"] == len(served.games)
    assert get(served, "/api/matches", tournament="c_p")["data"] == []


def test_tournaments_and_overview_count_what_the_build_holds(served):
    matches, games = served.tables["matches"], served.tables["games"]
    rounds = served.tables["rounds"].merge(games[["GameID", "MatchID"]]).merge(matches)
    per_season = [
        {
            "season": int(season),
            "series": len(group),
            "maps": int(games.MatchID.isin(group.MatchID).sum()),
            "rounds": int((rounds.Season == season).sum()),
            "split": group.Split.iloc[0],
        }
        for season, group in matches.groupby("Season")
    ]
    overview = get(served, "/api/overview")["data"]
    assert overview["seasons"] == per_season
    assert (overview["first_season"], overview["last_season"]) == (2022, 2026)
    assert (
        overview["rounds"] == len(served.tables["rounds"]) == sum(s["rounds"] for s in per_season)
    )
    assert overview["series"] == len(matches) and overview["games"] == len(games)
    assert "Corrode" in overview["maps"]
    tournaments = get(served, "/api/tournaments")["data"]
    assert [(t["season"], t["series"], t["maps"]) for t in tournaments] == [
        (s["season"], s["series"], s["maps"]) for s in per_season[::-1]
    ]
    assert [t["id"] for t in get(served, "/api/tournaments", season=2024)["data"]] == [
        int(matches[matches.Season == 2024].TournamentID.iloc[0])
    ]


@pytest.mark.parametrize("season", [None, 2022, 2025, 2026, 2030])
def test_player_listings_equal_live_aggregation_all_time_and_per_season(served, season):
    params = {} if season is None else {"season": season}
    total, rows = live_player_list_queries(served.version, season=season)
    with served.engine.connect() as connection:
        live = connection.execute(rows).mappings().all()
        live_total = connection.scalar(total)
    listing = get(served, "/api/players", page_size=100, **params)
    assert listing["meta"]["total"] == live_total == len(listing["data"])
    assert [row["id"] for row in listing["data"]] == [row["id"] for row in live]
    for row, expected in zip(listing["data"], live):
        expected = PlayerOut.model_validate(dict(expected)).model_dump()
        assert row == pytest.approx(expected)
    # And against the build's own tables: maps played and the mean of the damage they have.
    board = served.tables["game_players"].merge(served.tables["games"][["GameID", "MatchID"]])
    board = board.merge(served.tables["matches"][["MatchID", "Season"]])
    if season is not None:
        board = board[board.Season == season]
    by_player = board.groupby("PlayerID").agg(games=("GameID", "count"), adr=("ADR", "mean"))
    assert {row["id"]: row["games"] for row in listing["data"]} == by_player.games.to_dict()
    for row in listing["data"]:
        assert row["adr"] == pytest.approx(by_player.adr[row["id"]])


def test_a_map_without_economy_and_overtime_without_it_serve_nulls(served):
    bare = game_where(served, Season=2024, MatchType="Week 2")
    rounds = get(served, f"/api/matches/{bare.GameID}/rounds")["data"]
    assert len(rounds) == bare.NumRounds
    assert all(r[name] is None for r in rounds for name in ECONOMY_OUT)
    assert all(0 < r["probability"] < 1 for r in rounds)

    overtime = game_where(served, Season=2025, MatchType="Week 4")
    response = get(served, f"/api/matches/{overtime.GameID}/rounds")
    rounds = response["data"]
    assert len(rounds) == 26
    assert all(r[name] is not None for r in rounds[:24] for name in ECONOMY_OUT)
    assert all(r[name] is None for r in rounds[24:] for name in ECONOMY_OUT)
    # Overtime sides are known: round 25 is played on the sides of round 1, then they swap.
    sides = [r["team1_side"] for r in rounds]
    assert sides[24] == sides[0] and sides[25] != sides[24]
    assert set(sides) == {"attack", "defend"}
    assert all(0 < r["probability"] < 1 for r in rounds)
    assert "unknown_overtime_side" not in response["meta"]
    built = served.tables["rounds"]
    built = built[built.GameID == overtime.GameID].sort_values("RoundNumber")
    assert [r["team1_loadout_value"] for r in rounds[:24]] == built.Team1_LoadoutValue[:24].tolist()


def test_missing_scoreboard_statistics_reach_the_client_as_null(served):
    no_damage = game_where(served, Season=2024, MatchType="Week 3")
    rows = get(served, f"/api/matches/{no_damage.GameID}/players")["data"]
    assert len(rows) == 10
    beta = [row for row in rows if row["team"] == "Beta"]
    alpha = [row for row in rows if row["team"] == "Alpha"]
    assert len(beta) == 5 and all(row["adr"] is None for row in beta)
    assert all(row["adr"] is not None and row["acs"] is not None for row in alpha)
    for row in beta:
        assert "Damage" not in row["impact"]["components"]
        assert row["impact"]["missing_components"] == ["Damage"]
        assert row["impact"]["missing_inputs"] == ["ADR"]
    for row in alpha:
        assert list(row["impact"]["components"]) == COMPONENTS
        assert row["impact"]["missing_components"] == row["impact"]["missing_inputs"] == []
    trend = get(served, f"/api/players/{player_named(served, 'Beta 4')}/trends")["data"]
    assert [point["game_id"] for point in trend] == served.games.GameID.tolist()
    assert [point["season"] for point in trend] == sorted(point["season"] for point in trend)
    assert all(point["tournament_name"] == "Cup" for point in trend)
    assert sum(point["adr"] is None for point in trend) == 5


def test_a_prediction_with_missing_components_goes_through_impact_and_coach(served):
    # Beta 4 has no kills-stats row on every "Week 2" map and no damage on every "Week 3" one.
    player_id = player_named(served, "Beta 4")
    target = game_where(served, Season=2025, MatchType="Week 2")
    impact = get(served, f"/api/players/{player_id}/impact", game_id=int(target.GameID))["data"]
    assert impact["impact"]["missing_components"] == ["Objectives", "Clutches"]
    assert impact["impact"]["missing_inputs"] == ["ClutchRate", "ObjectiveRate"]
    assert list(impact["impact"]["components"]) == ["Combat", "Openings", "Damage", "Assists"]
    assert 0 <= impact["impact"]["score"] <= 100

    response = served.client.post(
        "/api/analysis/coach", json={"player_id": player_id, "game_id": int(target.GameID)}
    )
    assert response.status_code == 200, response.text
    report = response.json()["data"]
    assert report["missing_components"] == ["Objectives", "Clutches"]
    assert {item["component"] for item in report["evidence"]} <= set(impact["impact"]["components"])
    assert "Objectives, Clutches" in report["limitations"][0]
    # Every earlier map is on the same agent: the nine latest, in order of play, newest first.
    earlier = served.games[served.games.Sequence < target.Sequence].GameID.tolist()[::-1]
    assert report["history_game_ids"] == earlier[:9]
    for item in report["evidence"]:
        value = impact["impact"]["components"][item["component"]]
        assert (item["value"], item["peer_mean"]) == (value["value"], value["peer_mean"])
        # Earlier maps without damage are left out of the Damage pattern, not read as zero.
        assert item["prior_count"] + item["prior_missing"] == 9
        assert item["prior_missing"] == (3 if item["component"] == "Damage" else 0)
    again = served.client.post(
        "/api/analysis/coach", json={"player_id": player_id, "game_id": int(target.GameID)}
    )
    assert again.json()["data"] == report

    latest = get(served, f"/api/players/{player_id}/impact")["data"]
    assert latest["game"]["id"] == int(served.games.GameID.iloc[-1])


def test_an_agent_and_a_map_the_model_never_saw_are_named(served):
    new_agent = game_where(served, Season=2026, MatchType="Week 1")
    rows = get(served, f"/api/matches/{new_agent.GameID}/players")["data"]
    unseen = {row["player_name"]: row["impact"]["unseen_categories"] for row in rows}
    assert unseen["Alpha 1"] == ["Agent"] and unseen["Alpha 2"] == []
    new_map = game_where(served, Map="Corrode")
    rows = get(served, f"/api/matches/{new_map.GameID}/players")["data"]
    assert all("Map" in row["impact"]["unseen_categories"] for row in rows)


def cache_headers(response):
    return response.headers.get("cache-control"), response.headers.get("cdn-cache-control")


def test_cache_headers_only_when_asked_and_only_on_successful_api_gets(served, monkeypatch):
    client = served.client
    coach = {
        "player_id": player_named(served, "Beta 4"),
        "game_id": int(game_where(served, Season=2025, MatchType="Week 2").GameID),
    }
    # Off by default: a local API sends none.
    assert cache_headers(client.get("/api/matches")) == (None, None)

    monkeypatch.setattr(settings, "cdn_cache_seconds", 86400)
    for url in ("/api/matches", "/api/models/metrics", "/api/players?season=2025"):
        response = client.get(url)
        assert response.status_code == 200, url
        assert cache_headers(response) == ("public, max-age=60", "max-age=86400"), url
    for response, status in (
        (client.get("/health"), 200),
        (client.get("/ready"), 200),
        (client.get("/api/matches/2147483647"), 404),
        (client.get("/api/matches", params={"page": 0}), 422),
        (client.get("/api/unknown"), 404),
        (client.post("/api/analysis/coach", json=coach), 200),
        (client.post("/api/analysis/round", json={}), 422),
    ):
        assert response.status_code == status, response.request.url
        assert cache_headers(response) == (None, None), response.request.url


def stored_reports(served):
    with served.engine.connect() as connection:
        return connection.scalar(select(func.count()).select_from(CoachingReport))


def test_the_coach_stores_a_report_unless_storage_is_off(served, monkeypatch):
    body = {
        "player_id": player_named(served, "Beta 4"),
        "game_id": int(game_where(served, Season=2025, MatchType="Week 3").GameID),
    }
    before = stored_reports(served)
    monkeypatch.setattr(settings, "store_coach_reports", False)
    off = served.client.post("/api/analysis/coach", json=body)
    assert off.status_code == 200, off.text
    assert off.json()["data"]["evidence"]
    assert stored_reports(served) == before

    monkeypatch.setattr(settings, "store_coach_reports", True)
    on = served.client.post("/api/analysis/coach", json=body)
    assert on.json()["data"] == off.json()["data"]
    assert stored_reports(served) == before + 1
    again = served.client.post("/api/analysis/coach", json=body)
    assert again.json()["data"] == on.json()["data"]
    assert stored_reports(served) == before + 1

    # Off again: a stored report is neither read nor replaced.
    monkeypatch.setattr(settings, "store_coach_reports", False)
    assert served.client.post("/api/analysis/coach", json=body).json()["data"] == on.json()["data"]
    assert stored_reports(served) == before + 1


def round_request(served, **body):
    response = served.client.post("/api/analysis/round", json=body)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_the_round_endpoint_serves_the_trained_model_with_and_without_economy(served):
    body = dict(
        map="Ascent",
        round_number=5,
        team1_pre_score=3,
        team2_pre_score=1,
        team1_side="attack",
        previous_win=1,
    )
    uses_economy = get(served, "/api/models")["data"]["feature_schema"]["round_request"]["economy"][
        "used_by_the_selected_model"
    ]
    without = round_request(served, **body)
    with_economy = round_request(served, **body, **ECONOMY_IN)
    assert without["data_quality"]["economy_used"] is False
    assert with_economy["data_quality"]["economy_sent"] is True
    assert with_economy["data_quality"]["economy_used"] is uses_economy
    for data in (without, with_economy):
        assert 0 < data["team1_probability"] < 1
        assert data["team1_probability"] + data["team2_probability"] == pytest.approx(1)
    if uses_economy:
        # In the artificial data the team that out-buys the other wins every round.
        assert with_economy["team1_probability"] > without["team1_probability"]
        behind = round_request(
            served,
            **body,
            team1_loadout_value=4000,
            team2_loadout_value=21000,
            team1_remaining_credits=400,
            team2_remaining_credits=2100,
        )
        assert behind["team1_probability"] < without["team1_probability"]
    swapped = round_request(
        served,
        map="Ascent",
        round_number=5,
        team1_pre_score=1,
        team2_pre_score=3,
        team1_side="defend",
        previous_win=0,
        team1_loadout_value=4000,
        team2_loadout_value=21000,
        team1_remaining_credits=400,
        team2_remaining_credits=2100,
    )
    assert with_economy["team1_probability"] + swapped["team1_probability"] == pytest.approx(
        1, abs=1e-6
    )
    partial = served.client.post("/api/analysis/round", json={**body, "team1_loadout_value": 21000})
    assert partial.status_code == 422
    assert (
        served.client.post("/api/analysis/round", json={**body, "patch": "9.0"}).status_code == 422
    )


def test_the_round_endpoint_takes_overtime_sides_and_tells_maps_apart(served):
    overtime = dict(
        map="Ascent", round_number=25, team1_pre_score=12, team2_pre_score=12, previous_win=0
    )
    attack = round_request(served, **overtime, team1_side="attack")
    defend = round_request(served, **overtime, team1_side="defend")
    assert attack["data_quality"]["side_known"] and defend["data_quality"]["side_known"]
    assert attack["context"]["team1_side"] == "attack"
    for data in (
        attack,
        defend,
        round_request(served, **overtime, **ECONOMY_IN, team1_side="attack"),
    ):
        assert 0 < data["team1_probability"] < 1
    quality = attack["data_quality"]
    assert (quality["map_in_dataset"], quality["map_in_training"]) == (True, True)
    # Corrode is in the dataset, in the test season only: the model was never fitted on it.
    corrode = round_request(served, **{**overtime, "map": "Corrode"}, team1_side="attack")
    assert corrode["data_quality"]["map_in_dataset"] is True
    assert corrode["data_quality"]["map_in_training"] is False
    nowhere = round_request(served, **{**overtime, "map": "Nowhere"}, team1_side="attack")
    assert nowhere["data_quality"]["map_in_dataset"] is False
    assert nowhere["data_quality"]["map_in_training"] is False


def write_research(served, performance, revision):
    """A saved research run with one row, for `performance`, naming the build `revision`."""
    served.research.mkdir(exist_ok=True)
    game = performance["game"]
    row = {
        "GameID": game["id"],
        "PlayerID": performance["player_id"],
        "MatchID": game["match_id"],
        "Map": game["map"],
        "Agent": performance["agent"],
        "NumRounds": game["num_rounds"],
    }
    for name in COMPONENTS:
        value = performance["impact"]["components"][name]["value"]
        row[f"{name}_observed"] = value
        for q, offset in ((0.1, -1.0), (0.5, 0.0), (0.9, 1.0)):
            row[f"candidate_calibrated_{name}_q{q}"] = value + offset
    pd.DataFrame([row]).to_parquet(served.research / "diagnostic-predictions.parquet")
    results = {
        "source_revision": revision,
        "nominal_coverage": 0.8,
        "confirmation": {
            "candidate_calibrated": {"by_component": {c: {"coverage": 0.8} for c in COMPONENTS}}
        },
    }
    (served.research / "results.json").write_text(json.dumps(results))
    names = ("results.json", "diagnostic-predictions.parquet")
    hashes = {n: hashlib.sha256((served.research / n).read_bytes()).hexdigest() for n in names}
    (served.research / "checksums.json").write_text(json.dumps(hashes))


def test_peer_ranges_are_unavailable_until_a_run_names_this_build(served):
    player_id = player_named(served, "Alpha 2")
    target = game_where(served, Season=2025, MatchType="Week 1")
    url = f"/api/players/{player_id}/peer-ranges"
    answer = get(served, url, game_id=int(target.GameID))["data"]
    assert answer["available"] is False and answer["components"] == {}
    assert "no saved research sample" in answer["reason"]
    assert served.client.get(url, params={"game_id": 1}).status_code == 404
    assert served.client.get(url).status_code == 422

    performance = get(served, f"/api/players/{player_id}/impact", game_id=int(target.GameID))[
        "data"
    ]
    # A run made from another build has a row for the same game and player. It is not used.
    write_research(served, performance, "0" * 64)
    with TestClient(app) as restarted:
        answer = restarted.get(url, params={"game_id": int(target.GameID)}).json()["data"]
    assert answer["available"] is False
    assert "no research sample exists for the dataset build" in answer["reason"]
    # The same run for this build is served after a restart.
    write_research(served, performance, served.revision)
    with TestClient(app) as restarted:
        answer = restarted.get(url, params={"game_id": int(target.GameID)}).json()["data"]
        other = restarted.get(
            f"/api/players/{player_named(served, 'Alpha 3')}/peer-ranges",
            params={"game_id": int(target.GameID)},
        ).json()["data"]
    assert answer["available"] is True and list(answer["components"]) == COMPONENTS
    assert other["available"] is False and "outside the saved research sample" in other["reason"]


def test_reimporting_changes_nothing_and_the_migration_backfill_agrees(served, monkeypatch):
    table = PlayerSeasonSummary.__table__

    def summaries():
        with served.engine.connect() as connection:
            rows = connection.execute(
                select(table).order_by(table.c.season, table.c.rank)
            ).mappings()
            return [dict(row) for row in rows]

    built = summaries()
    assert len(built) == 10 * 5 and {row["games"] for row in built} == {3, 4}
    monkeypatch.setattr(import_data, "engine", served.engine)
    monkeypatch.setattr(import_data, "upsert", lambda *a: pytest.fail("Nothing to import"))
    for name in ("rebuild_player_summaries", "refresh_query_statistics"):
        monkeypatch.setattr(import_data, name, lambda *a: pytest.fail("Totals are complete"))
    import_data.import_version(served.version)
    assert summaries() == built
    # A database imported before the table existed gets the same rows from the migration.
    monkeypatch.setattr(settings, "database_url", served.engine.url.render_as_string(False))
    config = Config("alembic.ini")
    command.downgrade(config, "e5b7c1d09a42")
    command.upgrade(config, "head")
    backfilled = summaries()
    assert [
        {k: v for k, v in row.items() if k not in ("acs", "adr", "score")} for row in backfilled
    ] == [{k: v for k, v in row.items() if k not in ("acs", "adr", "score")} for row in built]
    for row, expected in zip(backfilled, built):
        assert row == pytest.approx(expected)
    assert get(served, "/ready")["data"]["status"] == "ready"


def test_the_request_names_match_the_model_inputs():
    assert [name.lower().replace("_", "") for name in ECONOMY_IN] == [
        name.lower().replace("_", "") for name in ECONOMY_VALUES
    ]
