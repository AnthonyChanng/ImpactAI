"""A value the dataset lacks reaches the client as null. Nothing is filled in or counted as zero."""

import pytest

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


@pytest.fixture
def client(tmp_path, monkeypatch):
    bare = ("Openings", "Damage", "Objectives", "Clutches")
    games = [
        game(1, 1, rounds=[ECONOMY, {}, {"team1_side": "defend"}]),
        # A map whose scoreboard has kills, deaths and assists only. Player 2 never played
        # another map, and nobody else ever played the agent "miks".
        game(
            2,
            2,
            rows=[
                played(1, missing=bare, **NO_STATISTICS),
                played(2, agent="miks", side=2, missing=bare, **NO_STATISTICS),
            ],
        ),
    ]
    with league_client(tmp_path, monkeypatch, games) as (api, _):
        yield api


def test_a_scoreboard_without_statistics_serves_nulls(client):
    rows = client.get("/api/matches/2/players").json()["data"]
    assert len(rows) == 2
    for row in rows:
        assert [row[name] for name in (*NO_STATISTICS, "hs_percent")] == [None] * 5
        assert (row["kills"], row["deaths"], row["assists"]) == (15, 12, 4)
    complete = client.get("/api/matches/1/players").json()["data"][0]
    assert (complete["acs"], complete["adr"], complete["first_kills"]) == (200, 130, 2)
    assert client.get("/api/players/1/matches").json()["data"][0]["acs"] is None


def test_player_averages_skip_missing_maps_and_are_null_without_any(client):
    listing = {row["id"]: row for row in client.get("/api/players").json()["data"]}
    # Player 1: the average is over the one map that has the value, not half of it.
    assert (listing[1]["games"], listing[1]["acs"], listing[1]["adr"]) == (2, 200, 130)
    assert (listing[2]["games"], listing[2]["acs"], listing[2]["adr"]) == (1, None, None)
    detail = client.get("/api/players/2").json()["data"]
    assert (detail["acs"], detail["adr"], detail["kills"]) == (None, None, 15)
    assert client.get("/api/players/1").json()["data"]["acs"] == 200


def test_trend_points_keep_missing_statistics_null(client):
    points = client.get("/api/players/1/trends").json()["data"]
    assert [(point["acs"], point["adr"]) for point in points] == [(200, 130), (None, None)]
    assert all(point["score"] == 50 for point in points)


def test_agent_averages_are_null_when_no_map_has_the_statistic(client):
    agents = {row["name"]: row for row in client.get("/api/agents").json()["data"]}
    assert (agents["miks"]["selections"], agents["miks"]["score"]) == (1, 50)
    assert [agents["miks"][name] for name in ("adr", "fkpr", "fdpr")] == [None] * 3
    # jett: two selections, one with statistics. Averages cover that one.
    assert agents["jett"]["selections"] == 2
    assert agents["jett"]["adr"] == 130
    assert agents["jett"]["fkpr"] == pytest.approx(2 / 20)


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
