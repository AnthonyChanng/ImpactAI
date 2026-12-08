"""Newest first, latest and earlier mean the order of play (`sequence`), never IDs.

The league below gives later maps lower IDs, as the dataset sometimes does (a final's page
can be created before the semifinal's), so an endpoint that ordered by ID would fail here.
"""

import pytest

from backend.app import main
from backend.tests.league import game, league_client, played

TOURNAMENTS = ((1, 2021, "Alpha Cup"), (2, 2021, "Beta_50% Masters"), (3, 2022, "Gamma Open"))
# Game IDs in order of play. Maps 80 and 70 are one series.
IN_ORDER = [90, 80, 70, 60, 50, 40]
GAME_KEYS = {
    "id",
    "match_id",
    "map",
    "map_number",
    "map_sequence",
    "season",
    "tournament_id",
    "tournament_name",
    "stage",
    "round_name",
    "series_sequence",
    "split",
    "team1_name",
    "team2_name",
    "team1_score",
    "team2_score",
    "num_rounds",
    "outcome_reliable",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    both = [played(1, score=70.0), played(2, agent="sova", side=2, score=40.0)]
    final = dict(tournament=3, round_name="Grand Final", split="validation", rows=both)
    games = [
        game(90, 1, match=900, tournament=1, round_name="Group A", rounds=[{}, {}]),
        game(
            80, 2, match=800, series_sequence=2, tournament=1, map="Bind", round_name="Semifinals"
        ),
        game(70, 3, match=800, series_sequence=2, tournament=1, map="Haven", number=2),
        game(60, 4, match=600, tournament=2, round_name="Grand Final"),
        game(50, 5, match=500, tournament=3, round_name="Opening", split="validation", rows=both),
        game(40, 6, match=400, rounds=[{}, {}, {}], **final),
    ]
    with league_client(tmp_path, monkeypatch, games, TOURNAMENTS) as (api, _):
        yield api


def ids(response, key="id"):
    assert response.status_code == 200, response.text
    return [row[key] for row in response.json()["data"]]


def test_matches_list_newest_first_by_order_of_play(client):
    assert ids(client.get("/api/matches")) == IN_ORDER[::-1]
    second_page = client.get("/api/matches", params={"page": 2, "page_size": 2})
    assert ids(second_page) == [60, 70]
    assert second_page.json()["meta"]["total"] == 6
    sequences = [row["map_sequence"] for row in client.get("/api/matches").json()["data"]]
    assert sequences == [6, 5, 4, 3, 2, 1]


def test_a_map_carries_its_season_tournament_stage_round_and_place(client):
    listed = {row["id"]: row for row in client.get("/api/matches").json()["data"]}
    detail = client.get("/api/matches/70").json()["data"]
    assert detail == listed[70]
    # Exactly these fields: no date, event or patch.
    assert set(detail) == GAME_KEYS
    assert detail == {
        **detail,
        "match_id": 800,
        "map": "Haven",
        "map_number": 2,
        "map_sequence": 3,
        "season": 2021,
        "tournament_id": 1,
        "tournament_name": "Alpha Cup",
        "stage": "Stage of Alpha Cup",
        "round_name": "Semifinals",
        "series_sequence": 2,
        "split": "train",
    }
    assert listed[80]["series_sequence"] == 2 and listed[80]["map_number"] == 1
    assert client.get("/api/matches/71").status_code == 404
    scoreboard = client.get("/api/matches/40/players").json()["data"]
    assert set(scoreboard[0]["game"]) == GAME_KEYS
    assert scoreboard[0]["game"]["tournament_name"] == "Gamma Open"


@pytest.mark.parametrize(
    "params,expected",
    [
        ({"season": 2022}, [40, 50]),
        ({"season": 2021}, [60, 70, 80, 90]),
        ({"season": 2023}, []),
        ({"tournament_id": 1}, [70, 80, 90]),
        ({"tournament_id": 2}, [60]),
        ({"tournament_id": 3, "season": 2021}, []),
        ({"tournament_id": 99}, []),
        ({"tournament": "masters"}, [60]),
        ({"tournament": "a"}, [40, 50, 60, 70, 80, 90]),
        ({"tournament": "open", "season": 2022, "page_size": 1}, [40]),
        # SQL wildcards are literal text: only one name holds an underscore or a percent sign.
        ({"tournament": "_"}, [60]),
        ({"tournament": "%"}, [60]),
        ({"tournament": "a_50%"}, [60]),
        ({"tournament": "Alpha%Cup"}, []),
        ({"tournament_id": 1, "map": "Bind"}, [80]),
        ({"season": 2022, "player": 2}, [40, 50]),
        ({"season": 2021, "player": 2}, []),
        ({"season": 2021, "agent": "jett", "tournament": "cup"}, [70, 80, 90]),
    ],
)
def test_matches_filter_by_season_tournament_and_tournament_name(client, params, expected):
    response = client.get("/api/matches", params=params)
    assert ids(response) == expected
    unpaged = client.get("/api/matches", params={**params, "page_size": 100})
    assert response.json()["meta"]["total"] == len(unpaged.json()["data"])


@pytest.mark.parametrize("removed", ["event", "date_from", "date_to"])
def test_matches_refuse_the_filters_the_dataset_cannot_answer(client, removed):
    response = client.get("/api/matches", params={removed: "2021-01-01"})
    assert response.status_code == 422
    assert removed in response.json()["error"]["message"]


@pytest.mark.parametrize(
    "url", ["/api/matches?season=latest", "/api/matches?tournament_id=x", "/api/matches?season=0"]
)
def test_matches_reject_malformed_filters(client, url):
    assert client.get(url).status_code == 422


def test_tournaments_list_newest_first_with_their_series_and_maps(client):
    response = client.get("/api/tournaments")
    assert ids(response) == [3, 2, 1]
    assert response.json()["meta"]["total"] == 3
    assert response.json()["data"][2] == {
        "id": 1,
        "season": 2021,
        "name": "Alpha Cup",
        "series": 2,
        "maps": 3,
    }
    assert ids(client.get("/api/tournaments", params={"season": 2021})) == [2, 1]
    assert ids(client.get("/api/tournaments", params={"season": 2030})) == []
    assert client.get("/api/tournaments", params={"season": "all"}).status_code == 422
    # Every listed tournament filters the matches list to its own maps.
    for row in response.json()["data"]:
        listed = client.get("/api/matches", params={"tournament_id": row["id"]}).json()
        assert listed["meta"]["total"] == row["maps"]


def test_player_matches_list_newest_first_by_order_of_play(client):
    response = client.get("/api/players/1/matches")
    assert [row["game"]["id"] for row in response.json()["data"]] == IN_ORDER[::-1]
    page = client.get("/api/players/1/matches", params={"page": 3, "page_size": 2}).json()
    assert [row["game"]["id"] for row in page["data"]] == [80, 90]
    assert [row["game"]["id"] for row in client.get("/api/players/2/matches").json()["data"]] == [
        40,
        50,
    ]


def test_trends_run_in_order_of_play_and_name_season_and_tournament(client, monkeypatch):
    points = client.get("/api/players/1/trends").json()["data"]
    assert [point["game_id"] for point in points] == IN_ORDER
    assert [point["map_sequence"] for point in points] == [1, 2, 3, 4, 5, 6]
    assert [point["season"] for point in points] == [2021] * 4 + [2022] * 2
    assert [point["tournament_id"] for point in points] == [1, 1, 1, 2, 3, 3]
    assert points[3]["tournament_name"] == "Beta_50% Masters"
    assert "date" not in points[0]
    # The window is the latest maps played, not the highest IDs.
    monkeypatch.setattr(main, "TREND_WINDOW", 3)
    latest = client.get("/api/players/1/trends").json()
    assert [point["game_id"] for point in latest["data"]] == [60, 50, 40]
    assert latest["meta"]["window"] == "latest 3 maps"


def test_impact_defaults_to_the_latest_map_played(client):
    latest = client.get("/api/players/1/impact").json()["data"]
    assert latest["game"]["id"] == 40 and latest["game"]["map_sequence"] == 6
    chosen = client.get("/api/players/1/impact", params={"game_id": 90}).json()["data"]
    assert chosen["game"]["id"] == 90
    assert client.get("/api/players/2/impact").json()["data"]["game"]["id"] == 40
    assert client.get("/api/players/2/impact", params={"game_id": 90}).status_code == 404


def test_a_scoreboard_lists_team_one_first_and_higher_scores_first(client):
    rows = client.get("/api/matches/50/players").json()["data"]
    assert [(row["team_side"], row["player_id"]) for row in rows] == [(1, 1), (2, 2)]


def test_overview_counts_series_maps_and_rounds_per_season(client):
    main.app.state.report = {"round": {"selected": "round"}, "player": {"selected": "player"}}
    main.app.state.audit = {"warnings": ["The dataset has no dates."]}
    response = client.get("/api/overview")
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["seasons"] == [
        {"season": 2021, "series": 3, "maps": 4, "rounds": 2, "split": "train"},
        {"season": 2022, "series": 2, "maps": 2, "rounds": 3, "split": "validation"},
    ]
    assert (data["first_season"], data["last_season"]) == (2021, 2022)
    assert (data["games"], data["series"], data["rounds"], data["players"]) == (6, 5, 5, 2)
    assert data["player_records"] == 8
    assert not {"trends", "coverage_start", "coverage_end"} & set(data)
    assert data["warnings"] == ["The dataset has no dates."]


def test_coverage_names_the_seasons_of_the_active_model():
    audit = {"splits": {"train": {"seasons": [2022, 2021]}, "test": {"seasons": [2026]}}}
    assert main.coverage(audit) == "VCT professional matches, seasons 2021–2026"
    assert main.coverage(None) == main.coverage({}) == "VCT professional matches"


def test_meta_no_longer_claims_the_old_dataset(client):
    meta = client.get("/api/matches").json()["meta"]
    assert meta["coverage"] == "VCT professional matches"
    assert meta["model_version"] == "v1-league-test"
