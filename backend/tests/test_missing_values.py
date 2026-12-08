"""A value the dataset lacks reaches the client as null. Nothing is filled in or counted as zero."""

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.app import main
from backend.app.models import GamePlayer, ImpactPrediction
from backend.tests.league import game, league_client, played

NO_STATISTICS = dict(acs=None, adr=None, first_kills=None, first_deaths=None)
ECONOMY = dict(
    team1_loadout_value=21000,
    team2_loadout_value=4000,
    team1_remaining_credits=2100,
    team2_remaining_credits=400,
    team1_buy_class="full-buy",
    team2_buy_class="eco",
)


BARE = ("Openings", "Damage", "Objectives", "Clutches")


@pytest.fixture
def client(tmp_path, monkeypatch):
    games = [
        game(1, 1, rounds=[ECONOMY, {}, {"team1_side": "defend"}]),
        # A map whose scoreboard has kills, deaths and assists only. Player 2 never played
        # another map, and nobody else ever played the agent "miks".
        game(
            2,
            2,
            rows=[
                played(1, missing=BARE, **NO_STATISTICS),
                played(2, agent="miks", side=2, missing=BARE, **NO_STATISTICS),
            ],
        ),
        game(3, 3),
    ]
    with league_client(tmp_path, monkeypatch, games) as (api, engine):
        api.engine = engine
        yield api


def test_a_scoreboard_without_statistics_serves_nulls(client):
    rows = client.get("/api/matches/2/players").json()["data"]
    assert len(rows) == 2
    for row in rows:
        assert [row[name] for name in (*NO_STATISTICS, "hs_percent")] == [None] * 5
        assert (row["kills"], row["deaths"], row["assists"]) == (15, 12, 4)
    complete = client.get("/api/matches/1/players").json()["data"][0]
    assert (complete["acs"], complete["adr"], complete["first_kills"]) == (200, 130, 2)
    newest_first = client.get("/api/players/1/matches").json()["data"]
    assert [row["acs"] for row in newest_first] == [200, None, 200]


def test_player_averages_skip_missing_maps_and_are_null_without_any(client):
    listing = {row["id"]: row for row in client.get("/api/players").json()["data"]}
    # Player 1: the average is over the two maps that have the value, not two thirds of it.
    assert (listing[1]["games"], listing[1]["acs"], listing[1]["adr"]) == (3, 200, 130)
    assert (listing[2]["games"], listing[2]["acs"], listing[2]["adr"]) == (1, None, None)
    detail = client.get("/api/players/2").json()["data"]
    assert (detail["acs"], detail["adr"], detail["kills"]) == (None, None, 15)
    assert client.get("/api/players/1").json()["data"]["acs"] == 200


def test_trend_points_keep_missing_statistics_null(client):
    points = client.get("/api/players/1/trends").json()["data"]
    assert [(point["acs"], point["adr"]) for point in points] == [
        (200, 130),
        (None, None),
        (200, 130),
    ]
    assert all(point["score"] == 50 for point in points)


def test_agent_averages_are_null_when_no_map_has_the_statistic(client):
    agents = {row["name"]: row for row in client.get("/api/agents").json()["data"]}
    assert (agents["miks"]["selections"], agents["miks"]["score"]) == (1, 50)
    assert [agents["miks"][name] for name in ("adr", "fkpr", "fdpr")] == [None] * 3
    # jett: three selections, two with statistics. Averages cover those two.
    assert agents["jett"]["selections"] == 3
    assert agents["jett"]["adr"] == 130
    assert agents["jett"]["fkpr"] == pytest.approx(2 / 20)


def test_agent_totals_are_computed_once_per_version_and_map(client, monkeypatch):
    first = client.get("/api/agents").json()
    on_ascent = client.get("/api/agents", params={"map": "Ascent"}).json()
    assert client.get("/api/agents", params={"map": "Nowhere"}).json()["data"] == []
    # Only answers with rows are kept: an unknown map name cannot grow the cache.
    assert set(main.app.state.agents_cache) == {
        ("v1-league-test", None),
        ("v1-league-test", "Ascent"),
    }
    with Session(client.engine) as db:
        db.execute(delete(ImpactPrediction))
        db.execute(delete(GamePlayer))
        db.commit()
    assert client.get("/api/agents").json() == first
    assert client.get("/api/agents", params={"map": "Ascent"}).json() == on_ascent
    monkeypatch.setattr(main, "CACHE_SECONDS", 0)
    assert client.get("/api/agents").json()["data"] == []


def test_rounds_serve_economy_or_null_never_zero(client):
    response = client.get("/api/matches/1/rounds")
    assert response.status_code == 200, response.text
    rounds = response.json()["data"]
    assert {name: rounds[0][name] for name in ECONOMY} == ECONOMY
    assert {name: rounds[1][name] for name in ECONOMY} == dict.fromkeys(ECONOMY)
    assert [r["team1_side"] for r in rounds] == ["attack", "attack", "defend"]
    assert all(r["probability"] == 0.6 for r in rounds)
    # Sides are known in this dataset, so nothing says otherwise.
    assert "unknown_overtime_side" not in response.json()["meta"]
    assert response.json()["meta"]["split"] == "train"


def test_impact_names_what_a_prediction_lacks(client):
    bare = client.get("/api/players/1/impact", params={"game_id": 2}).json()["data"]["impact"]
    assert list(bare["components"]) == ["Combat", "Assists"]
    assert bare["missing_components"] == list(BARE)
    assert bare["missing_inputs"] == ["FKPR", "FDPR", "ADR", "ObjectiveRate", "ClutchRate"]
    assert bare["unseen_categories"] == []
    complete = client.get("/api/players/1/impact", params={"game_id": 3}).json()["data"]["impact"]
    assert len(complete["components"]) == 6
    assert complete["missing_components"] == complete["missing_inputs"] == []
    scoreboard = client.get("/api/matches/2/players").json()["data"]
    assert all(row["impact"]["missing_components"] == list(BARE) for row in scoreboard)


def test_coach_assesses_only_the_components_a_map_has(client):
    response = client.post("/api/analysis/coach", json={"player_id": 1, "game_id": 2})
    assert response.status_code == 200, response.text
    report = response.json()["data"]
    assert report["missing_components"] == list(BARE)
    assert {item["component"] for item in report["evidence"]} == {"Combat", "Assists"}
    assert "Only 2 of 6 components" in report["assessment"]
    assert "Openings, Damage, Objectives, Clutches" in report["limitations"][0]
    assert "not counted as zero" in report["limitations"][0]
    # Assists is below the threshold here; the four missing components are not weaknesses.
    assert report["assessment"].startswith("1 component falls below")


def test_coach_does_not_count_an_earlier_map_that_lacks_the_component(client):
    response = client.post("/api/analysis/coach", json={"player_id": 1, "game_id": 3})
    assert response.status_code == 200, response.text
    report = response.json()["data"]
    assert report["history_game_ids"] == [2, 1]
    assert report["missing_components"] == []
    by_component = {item["component"]: item for item in report["evidence"]}
    # Combat is on both earlier maps. The others are on one of them: the bare map is left
    # out of the count, not counted as a zero.
    assert (by_component["Combat"]["prior_count"], by_component["Combat"]["prior_missing"]) == (
        2,
        0,
    )
    others = [item for name, item in by_component.items() if name not in ("Combat", "Assists")]
    assert others
    for item in others:
        assert (item["prior_count"], item["prior_below"], item["prior_missing"]) == (1, 1, 1)
        assert item["prior_median_z"] == -0.8
        assert "1 more earlier games lack this component" in item["statement"]
