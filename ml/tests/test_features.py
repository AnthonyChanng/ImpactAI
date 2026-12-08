"""Artificial rows check how inputs are built, above all what happens to a missing one."""

import json

import numpy as np
import pandas as pd
import pytest

from ml.explainability.explain import fold_imputed
from ml.features.build import (
    BUY_LEVELS,
    ECONOMY_VALUES,
    PLAYER_NUM,
    ROUND_CAT,
    ROUND_ECONOMY,
    ROUND_NUM,
    buy_level,
    economy_features,
    has_economy,
    player_features,
    round_inputs,
    scoreboard_controls,
    swap_round,
)
from ml.models.context import ContextIndex
from ml.models.round import RoundModel, with_economy
from ml.preprocessing.dataset import check_frames, load_frames
from ml.preprocessing.vct_build import build, buy_class, write
from ml.tests.vct_dataset import model_dataset


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """The artificial dataset, built: its directory and the build report."""
    root = tmp_path_factory.mktemp("built")
    return root / "normalized", write(
        *build(model_dataset(root / "vct").write()), root / "normalized"
    )


@pytest.fixture
def rounds():
    """One map of six rounds. Rounds 5 and 6 have no economy."""
    return pd.DataFrame(
        {
            "GameID": [1] * 6,
            "RoundNumber": range(1, 7),
            "Map": ["Ascent"] * 6,
            "Team1_PreScore": [0, 1, 1, 2, 2, 3],
            "Team2_PreScore": [0, 0, 1, 1, 2, 2],
            "Team1_Side": ["attack"] * 6,
            "Team1_RoundWon": [1, 0, 1, 0, 1, 0],
            "Team1_LoadoutValue": [3900, 21000, 4000, 12000, None, None],
            "Team2_LoadoutValue": [4000, 6000, 21500, 12000, None, None],
            "Team1_RemainingCredits": [100, 900, 0, 2500, None, None],
            "Team2_RemainingCredits": [0, 3000, 400, 2500, None, None],
        }
    )


def test_buy_level_uses_the_bands_of_the_build():
    values = pd.Series([0, 4900, 5000, 9900, 10000, 19900, 20000, 36200, None])
    assert buy_level(values).tolist()[:-1] == [0, 0, 1, 1, 2, 2, 3, 3]
    assert np.isnan(buy_level(values).iloc[-1])
    assert buy_class(values).map(BUY_LEVELS).tolist()[:-1] == buy_level(values).tolist()[:-1]
    assert pd.isna(buy_class(values).iloc[-1])


def test_missing_economy_stays_missing_and_is_never_zero(rounds):
    x = round_inputs(rounds)
    assert list(x) == ROUND_CAT + ROUND_NUM + ROUND_ECONOMY
    assert x.loc[1, ["LoadoutDiff", "RemainingCreditsDiff", "BuyClassDiff"]].tolist() == [
        15000,
        -2100,
        2,
    ]
    assert x.loc[4:, ROUND_ECONOMY].isna().all().all()
    assert has_economy(x).tolist() == [True] * 4 + [False] * 2
    # Zero is a real value and is kept as one: round 3, where Team 1 had no credits left.
    assert x.loc[2, "Team1_RemainingCredits"] == 0
    # A request that sends no economy at all is every column missing, not an error.
    bare = economy_features(rounds.drop(columns=ECONOMY_VALUES))
    assert bare.isna().all().all() and not has_economy(bare).any()


def test_swapping_the_teams_swaps_their_economy(rounds):
    x = round_inputs(rounds)
    swapped = swap_round(x)
    assert swapped.Team1_LoadoutValue.tolist()[:4] == x.Team2_LoadoutValue.tolist()[:4]
    assert swapped.Team2_RemainingCredits.tolist()[:4] == x.Team1_RemainingCredits.tolist()[:4]
    assert swapped.BuyClassDiff.tolist()[:4] == (-x.BuyClassDiff).tolist()[:4]
    assert swapped.loc[4:, ROUND_ECONOMY].isna().all().all()
    pd.testing.assert_frame_equal(swap_round(swapped), x)
    # The differences of the swapped frame are those of its swapped values.
    pd.testing.assert_frame_equal(with_economy(swapped), swapped)


class Constant:
    """Stands in for a fitted estimator and remembers the rows it was asked about."""

    def __init__(self, probability):
        self.probability, self.asked = probability, []

    def predict_proba(self, x):
        self.asked.append(x.copy())
        p = np.full(len(x), self.probability)
        return np.column_stack([1 - p, p])


def test_rounds_without_economy_go_to_the_fallback(rounds):
    x = round_inputs(rounds)
    primary, fallback = Constant(0.9), Constant(0.2)
    model = RoundModel(primary, fallback)
    assert model.predict_proba(x)[:, 1].tolist() == [0.9] * 4 + [0.2] * 2
    assert primary.asked[0].index.tolist() == [0, 1, 2, 3]
    assert fallback.asked[0].index.tolist() == [4, 5]
    # One value of the four is not economy: the fallback answers.
    partial = x.assign(Team2_RemainingCredits=np.nan)
    assert model.predict_proba(partial)[:, 1].tolist() == [0.2] * 6
    # A frame without the economy columns, as the endpoint sends today, still gets answers.
    assert model.predict_proba(x[ROUND_CAT + ROUND_NUM])[:, 1].tolist() == [0.2] * 6


def test_one_model_for_every_round_is_given_missing_economy_as_missing(rounds):
    x = round_inputs(rounds)
    primary = Constant(0.6)
    assert RoundModel(primary).predict_proba(x)[:, 1].tolist() == [0.6] * 6
    assert primary.asked[0].loc[4:, ROUND_ECONOMY].isna().all().all()
    assert RoundModel(primary).predict_proba(x[ROUND_CAT + ROUND_NUM]).shape == (6, 2)
    assert primary.asked[1][ROUND_ECONOMY].isna().all().all()


def scoreboard(**changes):
    row = {
        "GameID": 1,
        "TeamSide": 1,
        "Agent": "jett",
        "Map": "Ascent",
        "NumRounds": 20,
        "Kills": 20,
        "Deaths": 10,
        "Assists": 4,
        "ADR": 150.0,
        "HS_Percent": 0.25,
        "FirstKills": 3.0,
        "FirstDeaths": 1.0,
        "Num_2Ks": 2.0,
        "Num_3Ks": 1.0,
        "Num_4Ks": 0.0,
        "Num_5Ks": 0.0,
        "OnevOne": 1.0,
        "OnevTwo": 0.0,
        "OnevThree": 0.0,
        "OnevFour": 0.0,
        "OnevFive": 0.0,
        "Plants": 2.0,
        "Defuses": 0.0,
    }
    return {**row, **changes}


def test_a_rate_is_missing_where_its_count_is():
    without_kills_stats = dict.fromkeys(
        ["Num_2Ks", "Num_3Ks", "Num_4Ks", "Num_5Ks", "Plants", "Defuses"]
        + ["OnevOne", "OnevTwo", "OnevThree", "OnevFour", "OnevFive"]
    )
    frame = pd.DataFrame(
        [
            scoreboard(),
            scoreboard(**without_kills_stats),
            scoreboard(ADR=None, FirstKills=None, FirstDeaths=None),
        ]
    ).astype({"Plants": float, "OnevOne": float})
    x = player_features(frame)
    assert x.loc[0, ["KPR", "ClutchRate", "ObjectiveRate", "MultiKillRate"]].tolist() == [
        1.0,
        0.05,
        0.1,
        0.15,
    ]
    # No clutch counts is no clutch rate. It is not a rate of zero.
    assert x.loc[1, ["ClutchRate", "ObjectiveRate", "MultiKillRate"]].isna().all()
    assert x.loc[1, ["KPR", "DPR", "APR", "FKPR"]].notna().all()
    assert x.loc[2, ["ADR", "FKPR", "FDPR", "NetFirstEngagements"]].isna().all()
    assert x[PLAYER_NUM].isna().sum().sum() == 2 + 3


def test_scoreboard_controls_are_missing_when_a_total_is_incomplete():
    rows = [scoreboard(TeamSide=1 + i // 5) for i in range(10)]
    rows[0]["ADR"] = None
    controls = scoreboard_controls(player_features(pd.DataFrame(rows)))
    assert controls.loc[:4, "Teammates_ADR"].isna().all()
    assert controls.loc[5:, "Opponents_ADR"].isna().all()
    assert controls.loc[5:, "Teammates_ADR"].eq(150).all()
    assert controls.Teammates_KPR.notna().all()


@pytest.fixture
def reference():
    """Sixty complete rows of one agent and map, and sixty without objectives or clutches."""
    rng = np.random.default_rng(0)
    frame = pd.DataFrame(
        {
            "Agent": ["jett"] * 120,
            "Map": ["Ascent"] * 120,
            "LengthBand": ["regulation"] * 120,
            "KPR": rng.normal(0.8, 0.1, 120),
            "DPR": rng.normal(0.7, 0.1, 120),
            "FKPR": rng.normal(0.1, 0.03, 120),
            "FDPR": rng.normal(0.1, 0.03, 120),
            "ADR": rng.normal(140, 20, 120),
            "APR": rng.normal(0.2, 0.05, 120),
            "ObjectiveRate": rng.normal(0.05, 0.02, 120),
            "ClutchRate": rng.normal(0.02, 0.01, 120),
        }
    )
    frame.loc[60:, ["ObjectiveRate", "ClutchRate"]] = np.nan
    return frame


def test_a_missing_component_is_left_out_and_named(reference):
    model = ContextIndex().fit(reference)
    # Reference means come from the rows that have the value.
    assert model.count.tolist() == [120, 120, 120, 120, 60, 60]
    assert model.mean[4] == pytest.approx(reference.ObjectiveRate[:60].mean())
    complete, partial = model.transform(reference.iloc[[0, 60]])
    assert complete["missing_components"] == []
    assert set(complete["components"]) == {
        "Combat",
        "Openings",
        "Damage",
        "Assists",
        "Objectives",
        "Clutches",
    }
    assert partial["missing_components"] == ["Objectives", "Clutches"]
    assert set(partial["components"]) == {"Combat", "Openings", "Damage", "Assists"}
    # The score is the mean of the components the row has: nothing stands in for the others.
    z = [item["z"] for item in partial["components"].values()]
    assert partial["score"] == pytest.approx(50 + 15 * np.mean(z))
    assert 0 <= partial["percentile"] <= 100
    json.dumps([complete, partial], allow_nan=False)


def test_context_does_not_depend_on_the_rows_it_scores(reference):
    model = ContextIndex().fit(reference)
    alone = model.transform(reference.iloc[[60]])[0]
    together = model.transform(reference.iloc[55:65])[5]
    assert alone == together
    unseen = reference.iloc[[0]].assign(Agent="waylay", Map="Corrode")
    result = model.transform(unseen)[0]
    assert result["peer_level"] == "global" and result["peer_count"] == 120
    assert result["exact_context_count"] == 0


def test_a_filled_in_term_moves_to_the_missing_indicator():
    names = ["numeric__ADR", "numeric__KPR", "numeric__missingindicator_ADR"]
    values = np.array([[0.3, 0.1, -0.2], [0.05, 0.4, 0.7]])
    inputs = pd.DataFrame({"ADR": [150.0, np.nan], "KPR": [0.8, 0.9]})
    folded = fold_imputed(values, names, inputs)
    assert folded[0].tolist() == [0.3, 0.1, -0.2]
    assert folded[1].tolist() == [0.0, 0.4, 0.75]
    np.testing.assert_allclose(folded.sum(axis=1), values.sum(axis=1))
    # A tree model has no indicator column, so nothing moves.
    np.testing.assert_array_equal(fold_imputed(values[:, :2], names[:2], inputs), values[:, :2])


def test_frames_carry_the_series_sequence_and_can_leave_the_test_season_out(built):
    normalized, written = built
    frames, report = load_frames(normalized)
    assert report["revision"] == written["revision"]
    assert {name: len(frame) for name, frame in frames.items()} == {
        "games": report["rows"]["games"],
        "players": report["rows"]["game_players"],
        "rounds": report["rows"]["rounds"],
    }
    for frame in frames.values():
        assert frame.groupby("MatchID").Sequence.nunique().eq(1).all()
        assert frame.groupby("Split").Season.unique().map(sorted).to_dict() == {
            "train": [2022, 2023, 2024],
            "validation": [2025],
            "test": [2026],
        }
    games = frames["games"].sort_values("Sequence")
    assert games.Season.is_monotonic_increasing and games.Sequence.is_unique
    assert check_frames(frames, report)["errors"] == []
    development, _ = load_frames(normalized, include_test=False)
    for frame in development.values():
        assert set(frame.Split) == {"train", "validation"} and frame.Season.max() == 2025
    assert "test" not in check_frames(development, report)["splits"]


def test_frame_checks_fail_closed(built):
    frames, report = load_frames(built[0])
    broken = {name: frame.copy() for name, frame in frames.items()}
    broken["rounds"].loc[0, "Team1_PreScore"] += 1
    broken["rounds"].loc[1, "Team1_LoadoutValue"] = np.nan
    broken["players"].loc[0, "Split"] = "test"
    errors = check_frames(broken, report)["errors"]
    assert "team 1 pre-score is not the earlier rounds" in errors
    assert "a round has part of its economy" in errors
    assert "players: series in two splits" in errors
