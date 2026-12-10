"""The API on real records: one whole tournament of the VCT build and the model trained on it.

Expected values are read from the build's own tables (data/normalized), not written down here.
The fixture is `real`, in conftest.py.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pandas as pd
import pytest

from backend.app import main
from backend.app.core.config import settings
from backend.tests.conftest import GAME, PLAYER

pytestmark = pytest.mark.dataset

ECONOMY = dict(
    team1_loadout_value=21000,
    team2_loadout_value=4000,
    team1_remaining_credits=2100,
    team2_remaining_credits=400,
)
ECONOMY_COLUMNS = {
    "Team1_LoadoutValue": "team1_loadout_value",
    "Team2_LoadoutValue": "team2_loadout_value",
    "Team1_RemainingCredits": "team1_remaining_credits",
    "Team2_RemainingCredits": "team2_remaining_credits",
    "Team1_BuyClass": "team1_buy_class",
    "Team2_BuyClass": "team2_buy_class",
}


def served(real, url, **params):
    response = real.client.get(url, params=params or None)
    assert response.status_code == 200, response.text
    return response.json()


def maybe(value):
    """A build value as the API serves it: None where the build has nothing."""
    return None if pd.isna(value) else value


@pytest.mark.parametrize(
    "url",
    [
        "/health",
        "/api/overview",
        "/api/matches",
        "/api/tournaments",
        f"/api/matches/{GAME}",
        f"/api/matches/{GAME}/players",
        f"/api/matches/{GAME}/rounds",
        "/api/players",
        "/api/players?season=2025",
        f"/api/players/{PLAYER}",
        f"/api/players/{PLAYER}/matches",
        f"/api/players/{PLAYER}/impact",
        f"/api/players/{PLAYER}/trends",
        "/api/models",
        "/api/models/metrics",
        "/api/analysis/global-features",
        "/api/agents",
    ],
)
def test_major_endpoints_serve_real_records(real, url):
    response = real.client.get(url)
    assert response.status_code == 200, response.text
    assert response.json()["data"]
    meta = response.json()["meta"]
    assert meta["model_version"] == real.version
    assert meta["coverage"] == "VCT professional matches, seasons 2021–2026"


def test_search_filters_pagination_and_missing(real):
    client = real.client
    name = real.tables["players"].set_index("PlayerID").PlayerName[PLAYER]
    row = real.board[(real.board.GameID == GAME) & (real.board.PlayerID == PLAYER)].iloc[0]
    game = real.games.set_index("GameID").loc[GAME]
    found = served(real, "/api/players", q=name, agent=row.Agent, map=game.Map)
    assert found["meta"]["total"] == 1
    assert found["data"][0]["id"] == PLAYER
    assert served(real, "/api/players", q="unavailable-player")["data"] == []
    assert len(served(real, "/api/players", page_size=3)["data"]) == 3
    for url in [
        "/api/players/-1",
        "/api/matches/99999999",
        f"/api/players/{PLAYER}/impact?game_id=99",
    ]:
        assert client.get(url).status_code == 404
    assert client.get("/api/matches?page_size=999").status_code == 422
    # Dates and events are gone: the old filters are refused, not ignored.
    for removed in ("date_from=2022-01-09", "date_to=2021-01-01", "event=Champions"):
        assert client.get(f"/api/matches?{removed}").status_code == 422


def test_season_and_tournament_filters_count_what_the_build_holds(real):
    (tournament,) = real.tables["tournaments"].itertuples()
    maps, series = len(real.games), len(real.tables["matches"])
    listed = served(real, "/api/tournaments")
    assert listed["data"] == [
        {
            "id": tournament.TournamentID,
            "season": tournament.Season,
            "name": tournament.Tournament,
            "series": series,
            "maps": maps,
        }
    ]
    assert served(real, "/api/tournaments", season=tournament.Season)["meta"]["total"] == 1
    assert served(real, "/api/tournaments", season=tournament.Season - 1)["data"] == []
    for filters, total in [
        ({"season": tournament.Season}, maps),
        ({"season": tournament.Season + 1}, 0),
        ({"tournament_id": tournament.TournamentID}, maps),
        ({"tournament_id": tournament.TournamentID + 1}, 0),
        ({"tournament": tournament.Tournament[-12:].upper()}, maps),
        ({"tournament": "100%"}, 0),
    ]:
        assert served(real, "/api/matches", **filters)["meta"]["total"] == total, filters
    players = real.board.PlayerID.nunique()
    assert served(real, "/api/players", season=tournament.Season)["meta"]["total"] == players
    assert served(real, "/api/players", season=tournament.Season + 1)["meta"]["total"] == 0
    overview = served(real, "/api/overview")["data"]
    assert overview["seasons"] == [
        {
            "season": tournament.Season,
            "series": series,
            "maps": maps,
            "rounds": len(real.tables["rounds"]),
            "split": real.tables["matches"].Split.iloc[0],
        }
    ]
    assert (overview["first_season"], overview["last_season"]) == (tournament.Season,) * 2


def test_newest_first_is_the_builds_order_of_play(real):
    newest_first = real.games.GameID[::-1].tolist()
    assert len(newest_first) > 100
    page = served(real, "/api/matches", page_size=100)
    assert [row["id"] for row in page["data"]] == newest_first[:100]
    rest = served(real, "/api/matches", page_size=100, page=2)
    assert [row["id"] for row in rest["data"]] == newest_first[100:]
    # A game carries its place in the season: no date, event or patch.
    first = page["data"][0]
    assert not {"date", "event", "patch"} & set(first)
    series = real.tables["matches"].set_index("MatchID").loc[first["match_id"]]
    assert (first["season"], first["round_name"], first["series_sequence"]) == (
        series.Season,
        series.MatchType,
        series.Sequence,
    )
    played = real.games[real.games.GameID.isin(real.board[real.board.PlayerID == PLAYER].GameID)]
    mine = served(real, f"/api/players/{PLAYER}/matches", page_size=100)
    assert [row["game"]["id"] for row in mine["data"]] == played.GameID[::-1].tolist()
    trend = served(real, f"/api/players/{PLAYER}/trends")
    assert [point["game_id"] for point in trend["data"]] == played.GameID.tolist()
    assert [point["map_sequence"] for point in trend["data"]] == played.Sequence.tolist()
    # With no game named, impact answers for the player's latest map.
    latest = served(real, f"/api/players/{PLAYER}/impact")["data"]
    assert latest["game"]["id"] == played.GameID.iloc[-1]


def test_scoreboard_and_round_consistency(real):
    game = real.games.set_index("GameID").loc[GAME]
    players = served(real, f"/api/matches/{GAME}/players")["data"]
    assert len(players) == 10
    assert sum(p["team_side"] == 1 for p in players) == 5
    board = real.board[real.board.GameID == GAME].set_index("PlayerID")
    for p in players:
        row = board.loc[p["player_id"]]
        assert (p["kills"], p["deaths"], p["assists"]) == (row.Kills, row.Deaths, row.Assists)
        assert (p["acs"], p["adr"]) == (maybe(row.ACS), maybe(row.ADR))
    assert all(p["impact"]["peer_count"] >= 50 for p in players)

    answer = served(real, f"/api/matches/{GAME}/rounds")
    rounds = answer["data"]
    assert len(rounds) == game.NumRounds == 48
    assert "unknown_overtime_side" not in answer["meta"]
    assert all(0 <= r["probability"] <= 1 for r in rounds)
    assert rounds[-1]["team1_pre_score"] + int(rounds[-1]["team1_won"]) == game.Team1_Rounds
    build = real.tables["rounds"]
    build = build[build.GameID == GAME].sort_values("RoundNumber")
    for r, row in zip(rounds, build.itertuples(index=False), strict=True):
        assert (r["number"], r["team1_side"]) == (row.RoundNumber, row.Team1_Side)
        assert r["team1_side"] in ("attack", "defend")
        for column, field in ECONOMY_COLUMNS.items():
            assert r[field] == maybe(getattr(row, column)), (row.RoundNumber, field)
    # This map has economy for regulation only. Overtime rounds serve null, never zero.
    assert all(r["team1_loadout_value"] is not None for r in rounds[:24])
    assert all(r[field] is None for r in rounds[24:] for field in ECONOMY_COLUMNS.values())


def test_inference_swaps_and_rejects_leakage(real):
    client = real.client
    body = {
        "map": "Ascent",
        "round_number": 5,
        "team1_pre_score": 3,
        "team2_pre_score": 1,
        "team1_side": "attack",
        "previous_win": 1,
    }
    swapped = {"team1_pre_score": 1, "team2_pre_score": 3, "team1_side": "defend"}
    swapped_economy = dict(
        team1_loadout_value=4000,
        team2_loadout_value=21000,
        team1_remaining_credits=400,
        team2_remaining_credits=2100,
    )
    answers = []
    for economy, other in (({}, {}), (ECONOMY, swapped_economy)):
        a = client.post("/api/analysis/round", json={**body, **economy})
        assert a.status_code == 200, a.text
        b = client.post("/api/analysis/round", json={**body, **swapped, "previous_win": 0, **other})
        assert a.json()["data"]["team1_probability"] + b.json()["data"][
            "team1_probability"
        ] == pytest.approx(1, abs=1e-6)
        quality = a.json()["data"]["data_quality"]
        assert quality["economy_sent"] is quality["economy_used"] is bool(economy)
        assert (quality["map_in_dataset"], quality["map_in_training"]) == (True, True)
        answers.append(a.json()["data"]["team1_probability"])
    # The model that reads economy gives another answer than the one that does not.
    assert answers[0] != answers[1]

    def status(**change):
        return client.post("/api/analysis/round", json={**body, **change}).status_code

    assert status(WinType_POST_ROUND="elim") == 422
    assert status(patch="Patch 3.0") == 422
    assert status(round_number=25) == 422
    assert status(team1_loadout_value=21000) == 422
    overtime = dict(round_number=25, team1_pre_score=12, team2_pre_score=12)
    for side in ("attack", "defend"):
        response = client.post("/api/analysis/round", json={**body, **overtime, "team1_side": side})
        assert response.status_code == 200, response.text
        assert response.json()["data"]["data_quality"]["side_known"] is True


def test_a_map_the_model_never_trained_on_is_reported(real):
    seen = main.maps_seen_in_training(main.app.state.bundle)
    in_dataset = set(main.app.state.audit["profiles"]["rounds"]["categories"]["Map"])
    assert seen and seen < in_dataset
    body = {
        "map": sorted(in_dataset - seen)[0],
        "round_number": 1,
        "team1_pre_score": 0,
        "team2_pre_score": 0,
        "team1_side": "attack",
        "previous_win": 0.5,
    }
    response = real.client.post("/api/analysis/round", json=body)
    assert response.status_code == 200, response.text
    quality = response.json()["data"]["data_quality"]
    assert (quality["map_in_dataset"], quality["map_in_training"]) == (True, False)


def test_peer_ranges_are_unavailable_for_this_build(real):
    answer = served(real, f"/api/players/{PLAYER}/peer-ranges", game_id=GAME)["data"]
    assert answer["available"] is False and answer["components"] == {}
    # A research run saved from the old dataset may be on this machine. Its game and player
    # IDs belong to another build, so it is not read.
    if settings.peer_interval_dir.exists():
        assert "no research sample exists for the dataset build" in answer["reason"]
    else:
        assert "no saved research sample is configured" in answer["reason"]


def test_coach_evidence_is_grounded_and_cache_is_idempotent(real):
    client = real.client
    body = {"player_id": PLAYER, "game_id": GAME}
    response = client.post("/api/analysis/coach", json=body)
    assert response.status_code == 200
    report = response.json()["data"]
    performance = served(real, f"/api/players/{PLAYER}/impact", game_id=GAME)["data"]
    assert report["evidence"]
    for evidence in report["evidence"]:
        component = performance["impact"]["components"][evidence["component"]]
        assert evidence["value"] == component["value"]
        assert evidence["peer_mean"] == component["peer_mean"]
        assert evidence["source"]["game_id"] == GAME
    assert report["missing_components"] == performance["impact"]["missing_components"]
    # History is the player's earlier series on the same agent, newest first.
    games = real.games.set_index("GameID")
    series = real.tables["matches"].set_index("MatchID").Sequence
    mine = real.board[real.board.PlayerID == PLAYER].set_index("GameID")
    earlier = [
        game_id
        for game_id in real.games.GameID[::-1]
        if game_id in mine.index
        and mine.Agent[game_id] == mine.Agent[GAME]
        and series[games.MatchID[game_id]] < series[games.MatchID[GAME]]
    ]
    assert report["history_game_ids"] == earlier[:9]
    assert report == client.post("/api/analysis/coach", json=body).json()["data"]
    fallback = client.post("/api/analysis/coach", json={**body, "use_llm": True}).json()["data"]
    assert fallback["evidence"] == report["evidence"]
    assert (
        client.post("/api/analysis/coach", json={"player_id": 1, "game_id": 99}).status_code == 404
    )


def test_cached_coach_provider_does_not_block_other_database_requests(real, monkeypatch):
    client = real.client
    body = {"player_id": PLAYER, "game_id": GAME}
    assert client.post("/api/analysis/coach", json=body).status_code == 200
    entered, release = Event(), Event()

    def slow_provider(report):
        entered.set()
        assert release.wait(timeout=5), "Test did not release the provider"
        return report

    monkeypatch.setattr(main, "optional_narration", slow_provider)
    with ThreadPoolExecutor(max_workers=2) as executor:
        pending = executor.submit(
            client.post, "/api/analysis/coach", json={**body, "use_llm": True}
        )
        try:
            assert entered.wait(timeout=2)
            other = executor.submit(client.get, f"/api/matches/{GAME}")
            assert other.result(timeout=2).status_code == 200
        finally:
            release.set()
        assert pending.result(timeout=2).status_code == 200
