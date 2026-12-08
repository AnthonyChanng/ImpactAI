"""POST /api/analysis/round follows the model version's round request contract.

The estimators here are stand-ins that answer from one input each, so a test can tell which of
the two served the request and what it was given. Routing, team swapping and the economy
columns run through the real code (ml.models.round, ml.features.build, ml.models.inference).
"""

import numpy as np
import pytest
from pydantic import ValidationError

from backend.app import main
from backend.app.schemas import ROUND_ECONOMY_FIELDS, RoundRequest
from backend.tests.league import game, league_client
from ml.features.build import ECONOMY_VALUES
from ml.models.round import RoundModel

ECONOMY = dict(
    team1_loadout_value=21000,
    team2_loadout_value=4000,
    team1_remaining_credits=2100,
    team2_remaining_credits=400,
)
ROUND_FIVE = dict(
    map="Ascent",
    round_number=5,
    team1_pre_score=3,
    team2_pre_score=1,
    team1_side="attack",
    previous_win=1,
)
OVERTIME = dict(
    map="Ascent",
    round_number=25,
    team1_pre_score=12,
    team2_pre_score=12,
    team1_side="defend",
    previous_win=0,
)


class Estimator:
    """P(Team 1 wins) = 0.5 + weight * column, and a record of every frame it was given."""

    def __init__(self, column, weight):
        self.column, self.weight, self.seen = column, weight, []

    def predict_proba(self, x):
        self.seen.append(x.copy())
        p = 0.5 + self.weight * x[self.column].to_numpy(dtype=float)
        return np.column_stack([1 - p, p])


@pytest.fixture
def served(tmp_path, monkeypatch):
    """The API with a two-part round model: `primary` reads the loadout difference and serves
    rounds that have economy, `fallback` reads the score difference and serves the rest."""
    primary, fallback = Estimator("LoadoutDiff", 0.00001), Estimator("ScoreDiff", 0.05)
    with league_client(tmp_path, monkeypatch, [game(1, 1)]) as (client, _):
        main.app.state.bundle = {
            "round_model": RoundModel(primary, fallback),
            "round_temperature": 1.0,
            "schema": {"round_request": {"economy": {"used_by_the_selected_model": True}}},
        }
        main.app.state.audit = {"profiles": {"rounds": {"categories": {"Map": {"Ascent": 20}}}}}
        yield client, primary, fallback


def ask(client, **body):
    response = client.post("/api/analysis/round", json=body)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_the_request_fields_are_the_four_model_inputs():
    assert list(ROUND_ECONOMY_FIELDS.values()) == ECONOMY_VALUES
    request = RoundRequest(**ROUND_FIVE, **ECONOMY)
    assert request.economy == dict(zip(ECONOMY_VALUES, [21000, 4000, 2100, 400]))
    assert RoundRequest(**ROUND_FIVE).economy is None


def test_with_economy_the_model_that_uses_it_answers(served):
    client, primary, fallback = served
    data = ask(client, **ROUND_FIVE, **ECONOMY)
    assert data["team1_probability"] == pytest.approx(0.5 + 0.00001 * 17000)
    assert data["team1_probability"] + data["team2_probability"] == pytest.approx(1)
    assert data["data_quality"]["economy_sent"] is True
    assert data["data_quality"]["economy_used"] is True
    assert data["context"] == {**ROUND_FIVE, **ECONOMY}
    assert not fallback.seen
    frame = primary.seen[0]
    assert frame[ECONOMY_VALUES].iloc[0].tolist() == [21000, 4000, 2100, 400]
    # The differences are computed by the model, not sent: full buy (3) against eco (0).
    assert (frame.LoadoutDiff[0], frame.RemainingCreditsDiff[0], frame.BuyClassDiff[0]) == (
        17000,
        1700,
        3,
    )
    assert (frame.Phase[0], frame.Team1_Side[0], frame.ScoreDiff[0]) == ("first_half", "attack", 2)
    assert "Patch" not in frame


def test_without_economy_the_fallback_answers_and_the_response_says_so(served):
    client, primary, fallback = served
    data = ask(client, **ROUND_FIVE)
    assert data["team1_probability"] == pytest.approx(0.5 + 0.05 * 2)
    assert data["data_quality"]["economy_sent"] is False
    assert data["data_quality"]["economy_used"] is False
    assert data["context"] == {**ROUND_FIVE, **dict.fromkeys(ECONOMY)}
    assert not primary.seen
    # Economy is missing for the fallback, never zero.
    assert fallback.seen[0][ECONOMY_VALUES].isna().all().all()
    # Four explicit nulls are the same as leaving the values out.
    assert ask(client, **ROUND_FIVE, **dict.fromkeys(ECONOMY)) == data


def test_zero_is_a_real_economy_value_not_an_absent_one(served):
    client, primary, _ = served
    data = ask(client, **ROUND_FIVE, **{**ECONOMY, "team2_loadout_value": 0})
    assert data["data_quality"]["economy_used"] is True
    assert primary.seen[0].LoadoutDiff[0] == 21000


@pytest.mark.parametrize(
    "sent",
    [
        ["team1_loadout_value"],
        ["team1_loadout_value", "team2_loadout_value"],
        ["team1_loadout_value", "team2_loadout_value", "team1_remaining_credits"],
        ["team2_loadout_value", "team1_remaining_credits", "team2_remaining_credits"],
    ],
)
def test_a_partial_economy_is_refused_not_answered_without_it(served, sent):
    client, primary, fallback = served
    body = {**ROUND_FIVE, **{name: ECONOMY[name] for name in sent}}
    response = client.post("/api/analysis/round", json=body)
    assert response.status_code == 422
    message = response.json()["error"]["fields"][0]["message"]
    assert "all four economy values or none" in message
    for name in ECONOMY:
        assert (name in message) == (name not in sent)
    assert not primary.seen and not fallback.seen


@pytest.mark.parametrize(
    "change",
    [
        {"team1_loadout_value": -1},
        {"team2_remaining_credits": "many"},
        {"team1_loadout_value": float("inf")},
        {"patch": "Patch 3.0"},
        {"WinType_POST_ROUND": "elim"},
        {"team1_buy_class": "eco"},
    ],
)
def test_invalid_economy_patch_and_post_round_fields_are_refused(change):
    with pytest.raises(ValidationError):
        RoundRequest(**{**ROUND_FIVE, **ECONOMY, **change})


def test_patch_is_no_longer_accepted_by_the_endpoint(served):
    client, _, _ = served
    response = client.post("/api/analysis/round", json={**ROUND_FIVE, "patch": "Patch 3.0"})
    assert response.status_code == 422
    assert response.json()["error"]["fields"][0]["location"] == ["body", "patch"]


@pytest.mark.parametrize("side", ["attack", "defend"])
def test_overtime_rounds_take_a_real_side(served, side):
    client, _, fallback = served
    data = ask(client, **{**OVERTIME, "team1_side": side})
    assert data["data_quality"]["side_known"] is True
    assert data["team1_probability"] == pytest.approx(0.5)
    frame = fallback.seen[0]
    assert (frame.Phase[0], frame.Team1_Side[0], frame.RoundNumber[0]) == ("overtime", side, 25)
    # The swapped call sees the other team on the other side.
    other = {"attack": "defend", "defend": "attack"}[side]
    assert fallback.seen[1].Team1_Side[0] == other


def test_overtime_with_economy_and_an_unknown_side_are_both_accepted(served):
    client, primary, _ = served
    with_economy = ask(client, **OVERTIME, **ECONOMY)
    assert with_economy["data_quality"]["economy_used"] is True
    assert primary.seen[0].Phase[0] == "overtime"
    unknown = ask(client, **{**OVERTIME, "team1_side": "unknown"})
    assert unknown["data_quality"]["side_known"] is False


def test_swapping_the_teams_gives_one_minus_the_probability(served):
    client, _, _ = served
    swapped_scores = dict(team1_pre_score=1, team2_pre_score=3, team1_side="defend", previous_win=0)
    swapped_economy = dict(
        team1_loadout_value=4000,
        team2_loadout_value=21000,
        team1_remaining_credits=400,
        team2_remaining_credits=2100,
    )
    for economy, other in (({}, {}), (ECONOMY, swapped_economy)):
        first = ask(client, **ROUND_FIVE, **economy)
        second = ask(client, **{**ROUND_FIVE, **swapped_scores}, **other)
        assert first["team1_probability"] + second["team1_probability"] == pytest.approx(1)


def test_economy_is_not_reported_as_used_by_a_model_without_economy_inputs(served):
    client, _, _ = served
    main.app.state.bundle["schema"]["round_request"]["economy"]["used_by_the_selected_model"] = (
        False
    )
    quality = ask(client, **ROUND_FIVE, **ECONOMY)["data_quality"]
    assert (quality["economy_sent"], quality["economy_used"]) == (True, False)


def test_the_response_separates_maps_of_the_dataset_from_maps_the_model_saw(served):
    client, _, _ = served
    # The stand-in model does not say what it was fitted on.
    quality = ask(client, **ROUND_FIVE)["data_quality"]
    assert (quality["map_in_dataset"], quality["map_in_training"]) == (True, None)
    assert (
        ask(client, **{**ROUND_FIVE, "map": "Corrode"})["data_quality"]["map_in_dataset"] is False
    )


def test_the_served_contract_leaves_out_the_note_about_the_old_endpoint(served):
    client, _, _ = served
    contract = main.app.state.bundle["schema"]["round_request"]
    contract["the_endpoint_today"] = "Sends Patch and no economy."
    main.app.state.report = {"round": {"selected": "round"}, "player": {"selected": "player"}}
    main.app.state.manifest = {"version": "v1-league-test"}
    served_contract = client.get("/api/models").json()["data"]["feature_schema"]["round_request"]
    assert served_contract == {"economy": {"used_by_the_selected_model": True}}
    assert "the_endpoint_today" in contract
