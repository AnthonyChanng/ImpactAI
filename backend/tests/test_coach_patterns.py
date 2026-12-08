"""Behavior tests for descriptive patterns, chronology, and report cache upgrades."""

from copy import deepcopy

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import CoachingReport, ImpactPrediction
from backend.app.services.coach import COACH_VERSION, evidence_coach
from backend.tests.league import VERSION, game, league_client, played
from ml.features.build import COMPONENTS


def performance(game_id=10, z=-0.8):
    return {
        "player_id": 1,
        "player_name": "Example",
        "agent": "jett",
        "game": {"id": game_id},
        "impact": {
            "model_version": "v1-pattern-test",
            "score": 50,
            "percentile": 50,
            "peer_count": 100,
            "peer_level": "agent_map",
            "components": {
                c: {"z": z if c != "Combat" else 0.8, "value": 0.1, "peer_mean": 0.2}
                for c in COMPONENTS
            },
        },
    }


def test_no_weakness_does_not_invent_review_priorities():
    report = evidence_coach(performance(z=0.2))
    assert report["assessment"].startswith("No clear weakness")
    assert all(e["category"] != "review_priority" for e in report["evidence"])


@pytest.mark.parametrize(
    "prior_z,count,expected",
    [(-0.8, 4, "repeated"), (0.1, 5, "isolated"), (-0.8, 3, "limited_history")],
)
def test_patterns_require_sufficient_repeated_prior_evidence(prior_z, count, expected):
    history = [performance(i, prior_z) for i in range(count)]
    report = evidence_coach(performance(), history)
    priorities = [e for e in report["evidence"] if e["category"] == "review_priority"]
    assert priorities
    assert all(e["pattern"] == expected for e in priorities)
    assert report["history_game_ids"] == list(range(count))


def game_at(place):
    """The ID of the map played at `place`. IDs do not sort like the order of play."""
    return place * 7 % 17


TARGET = game_at(12)


@pytest.fixture
def pattern_client(tmp_path, monkeypatch):
    # Sixteen maps in order of play. The target is at place 12. Places 1 to 11 are earlier
    # series, one of them on another agent. Place 13 is the second map of the target's series,
    # and places 14 to 16 are later series.
    games = []
    for place in range(1, 17):
        series = 12 if place == 13 else place
        games.append(
            game(
                game_at(place),
                place,
                match=100 - series,
                series_sequence=series,
                number=2 if place == 13 else 1,
                split="validation",
                rows=[played(agent="sage" if place == 4 else "jett")],
            )
        )
    with league_client(tmp_path, monkeypatch, games) as (client, engine):
        with Session(engine) as db:
            db.add(
                CoachingReport(
                    game_id=TARGET, player_id=1, version=VERSION, report={"coach_version": "old"}
                )
            )
            db.commit()
        yield client, engine


def test_coach_history_is_the_nine_latest_same_agent_maps_of_earlier_series(pattern_client):
    client, engine = pattern_client
    response = client.post("/api/analysis/coach", json={"player_id": 1, "game_id": TARGET})
    assert response.status_code == 200, response.text
    report = response.json()["data"]
    # Newest first. Not place 4 (another agent), not place 1 (a tenth map), not the same
    # series, and nothing played later.
    assert report["history_game_ids"] == [game_at(p) for p in (11, 10, 9, 8, 7, 6, 5, 3, 2)]
    assert report["history_count"] == 9
    assert report["coach_version"] == COACH_VERSION
    with Session(engine) as db:
        cached = db.scalar(select(CoachingReport))
        old_signature = cached.report["history_signature"]
        impact = db.get(ImpactPrediction, (game_at(11), 1, VERSION))
        detail = deepcopy(impact.detail)
        detail["components"]["Openings"]["z"] = 0.4
        impact.detail = detail
        db.commit()
    again = client.post("/api/analysis/coach", json={"player_id": 1, "game_id": TARGET})
    assert again.status_code == 200
    with Session(engine) as db:
        assert db.scalar(select(CoachingReport)).report["history_signature"] != old_signature


def test_the_first_map_played_has_no_history(pattern_client):
    client, _ = pattern_client
    first = client.post("/api/analysis/coach", json={"player_id": 1, "game_id": game_at(1)})
    assert first.json()["data"]["history_game_ids"] == []
    # The second map of a series sees the same earlier series as the first, and not the first.
    second = client.post("/api/analysis/coach", json={"player_id": 1, "game_id": game_at(13)})
    assert second.json()["data"]["history_game_ids"][0] == game_at(11)
    assert TARGET not in second.json()["data"]["history_game_ids"]


def test_peer_range_endpoint_is_optional_and_checks_performance_exists(pattern_client):
    client, _ = pattern_client
    response = client.get(f"/api/players/1/peer-ranges?game_id={TARGET}")
    assert response.status_code == 200
    assert response.json()["data"]["available"] is False
    assert client.get("/api/players/1/peer-ranges?game_id=999").status_code == 404
