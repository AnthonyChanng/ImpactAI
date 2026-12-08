"""Artificial fixtures check the evaluation arithmetic; they are not evaluation data."""

import json
import math

import numpy as np
import pandas as pd
import pytest

from ml import evaluate
from ml.evaluate import (
    BuyClassBaseline,
    cluster_weights,
    expected_calibration_error,
    grouped_mean_abs,
    original_feature,
    paired_bootstrap,
    reliability_bins,
    score,
)
from ml.features.build import ROUND_CAT, ROUND_ECONOMY, ROUND_NUM, economy_features
from ml.models.inference import load_bundle, probabilities
from ml.preprocessing.vct_build import build, write
from ml.tests.trained_version import forced_version
from ml.tests.vct_dataset import model_dataset


def test_ece_matches_hand_computation():
    # One prediction per bin: |0-0.1|, |1-0.9|, |1-0.8|, |0-0.3| averaged over four rows.
    y = [0, 1, 1, 0]
    p = [0.1, 0.9, 0.8, 0.3]
    assert expected_calibration_error(y, p) == pytest.approx((0.1 + 0.1 + 0.2 + 0.3) / 4)


def test_ece_pools_rows_within_a_bin_and_places_one_in_the_last_bin():
    # Both rows land in [0.9, 1.0]: mean prediction 0.95, observed rate 0.5.
    assert expected_calibration_error([1, 0], [0.9, 1.0]) == pytest.approx(0.45)
    # A perfectly calibrated bin contributes nothing.
    assert expected_calibration_error([1, 0, 1, 0], [0.5] * 4) == pytest.approx(0.0)


def test_ece_weights_equal_repeated_rows():
    y, p = np.array([0, 1, 1]), np.array([0.2, 0.25, 0.7])
    weights = np.array([2, 0, 3])
    repeated = expected_calibration_error(np.repeat(y, weights), np.repeat(p, weights))
    assert expected_calibration_error(y, p, weights=weights) == pytest.approx(repeated)


def test_reliability_bins_skip_empty_bins():
    bins = reliability_bins([0, 1, 1], [0.05, 0.62, 0.68])
    assert [b["n"] for b in bins] == [1, 2]
    assert bins[1]["mean_predicted"] == pytest.approx(0.65)
    assert bins[1]["observed"] == pytest.approx(1.0)


def test_score_reference_values():
    y = np.array([0, 1, 0, 1])
    constant = score(y, np.full(4, 0.5))
    assert constant["log_loss"] == pytest.approx(math.log(2))
    assert constant["brier"] == pytest.approx(0.25)
    assert constant["roc_auc"] == pytest.approx(0.5)
    assert constant["accuracy"] == pytest.approx(0.5)  # p >= 0.5 always predicts class 1
    sharp = score(y, np.array([0.1, 0.9, 0.2, 0.8]))
    assert sharp["roc_auc"] == 1.0
    assert sharp["accuracy"] == 1.0


def test_cluster_weights_keep_series_together():
    codes = np.array([0, 0, 0, 1, 1, 2])
    rng = np.random.default_rng(0)
    for _ in range(50):
        w = cluster_weights(codes, 3, rng)
        # Every row of a series carries the same weight, and 3 series are drawn in total.
        assert len(set(w[:3])) == 1 and len(set(w[3:5])) == 1
        assert w[0] + w[3] + w[5] == 3


def test_paired_bootstrap_pairs_models_and_is_reproducible():
    rng = np.random.default_rng(1)
    groups = np.repeat(np.arange(40), 5)
    y = rng.integers(0, 2, len(groups))
    good = np.clip(0.5 + 0.3 * (y - 0.5) + rng.normal(0, 0.1, len(y)), 0.01, 0.99)
    predictions = {"A": good, "B": good.copy(), "C": np.full(len(y), 0.5)}
    first = paired_bootstrap(groups, y, predictions, [("A", "B"), ("A", "C")], resamples=200)
    second = paired_bootstrap(groups, y, predictions, [("A", "B"), ("A", "C")], resamples=200)
    assert first == second
    # Identical models differ by exactly zero on every paired resample.
    assert first["differences"]["A - B"]["log_loss"]["ci95"] == [0.0, 0.0]
    assert first["differences"]["A - B"]["log_loss"]["verdict"] == "no clear difference"
    # An informative model clearly beats a constant on log loss and AUC.
    assert first["differences"]["A - C"]["log_loss"]["verdict"] == "A better"
    assert first["differences"]["A - C"]["roc_auc"]["verdict"] == "A better"
    assert first["clusters"] == 40


def economy_rounds():
    """Eight rounds won by the bigger buy, then two rounds that have no economy."""
    loadouts = [(21000, 3000), (3000, 21000), (12000, 6000), (6000, 12000)] * 2
    frame = pd.DataFrame(loadouts + [(None, None)] * 2, columns=["Team1_LoadoutValue", "b"])
    frame = frame.rename(columns={"b": "Team2_LoadoutValue"})
    frame["Team1_RemainingCredits"] = frame.Team1_LoadoutValue * 0 + 500
    frame["Team2_RemainingCredits"] = frame.Team2_LoadoutValue * 0 + 500
    x = economy_features(frame).assign(
        Team1_PreScore=0, Team2_PreScore=0, ScoreDiff=0, PreviousWin=0.5, Team1_Side="attack"
    )
    won = pd.Series([1, 0, 1, 0] * 2 + [1, 0])
    return x, won


def test_buy_class_baseline_uses_only_the_difference_and_is_half_without_economy():
    x, won = economy_rounds()
    assert x.BuyClassDiff.tolist()[:4] == [3, -3, 1, -1]
    baseline = BuyClassBaseline().fit(x, won, pd.Series(True, index=x.index))
    assert baseline.training_rounds == 8
    p = probabilities(baseline, x, symmetric=True, temperature=0.7)
    assert p[0] > p[2] > 0.5 > p[3] > p[1]
    # No economy, no information: 0.5, whatever the temperature and the other columns say.
    assert p[8:].tolist() == [0.5, 0.5]
    # Swapping the teams gives one minus the probability.
    swapped = x.assign(
        Team1_LoadoutValue=x.Team2_LoadoutValue, Team2_LoadoutValue=x.Team1_LoadoutValue
    )
    np.testing.assert_allclose(p + probabilities(baseline, swapped, True, 0.7), 1)


def test_transformed_names_map_to_their_input_feature():
    features = ROUND_CAT + ROUND_NUM + ROUND_ECONOMY
    assert original_feature("category__Team1_Side_attack", features) == "Team1_Side"
    assert original_feature("numeric__Team1_PreScore", features) == "Team1_PreScore"
    assert original_feature("category__Map_Lotus", features) == "Map"
    assert original_feature("numeric__Team1_LoadoutValue", features) == "Team1_LoadoutValue"
    assert original_feature("numeric__missingindicator_LoadoutDiff", features) == "LoadoutDiff"
    with pytest.raises(ValueError):
        original_feature("numeric__Unknown", features)


def test_one_hot_contributions_are_summed_before_absolute_value():
    names = ["category__Map_Ascent", "category__Map_Bind", "numeric__RoundNumber"]
    # Map columns cancel within each row, so Map's grouped contribution is zero.
    values = np.array([[0.4, -0.4, 0.1], [-0.2, 0.2, -0.3]])
    ranking = grouped_mean_abs(values, names, ["Map", "RoundNumber"])
    assert ranking == [
        {"feature": "RoundNumber", "mean_abs_shap": pytest.approx(0.2)},
        {"feature": "Map", "mean_abs_shap": pytest.approx(0.0)},
    ]


def test_evaluation_scores_a_trained_version_on_its_test_season(trained, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    output, figure = tmp_path / "evaluation.json", tmp_path / "figures" / "calibration.png"
    evaluate.main(
        ["--version", trained.version, "--data-dir", str(trained.normalized)]
        + ["--artifacts", str(trained.artifacts), "--output", str(output)]
        + ["--figure", str(figure), "--resamples", "20"]
    )
    report = json.loads(output.read_text())
    assert figure.stat().st_size > 0
    assert report["version"] == trained.version
    assert report["source_revision"] == trained.build["revision"]
    counts = trained.metrics["round"]["rows_by_split"]["test"]
    populations = report["round"]
    assert populations["all_test_rounds"]["rows"] == counts["rounds"]
    assert populations["test_rounds_without_economy"]["rows"] == counts["predicted_without_economy"]
    assert (
        populations["test_rounds_with_economy"]["rows"]
        == counts["rounds"] - counts["predicted_without_economy"]
    )
    for population in populations.values():
        assert set(population["models"]) == {"B0", "B1", "B2", "M"}
        assert set(population["differences"]) == {"M - B0", "M - B1", "M - B2"}
        assert population["resamples"] == 20
        assert population["models"]["B0"]["log_loss"]["estimate"] == pytest.approx(np.log(2))
    # B1 has nothing to look at on a round without economy: there it is B0.
    blind = populations["test_rounds_without_economy"]["models"]["B1"]
    assert blind["log_loss"]["estimate"] == pytest.approx(np.log(2))
    assert blind["log_loss"]["ci95"] == pytest.approx([np.log(2)] * 2)
    # With economy, in a fixture where the winner always out-buys the loser, it is not.
    sighted = populations["test_rounds_with_economy"]["models"]["B1"]
    assert sighted["log_loss"]["estimate"] < 0.5
    assert report["b1_coefficient"] > 0
    assert report["round_swap_error"] < 1e-9
    assert set(report["player"]["test"]["models"]) == {"B0", "KD", "ACS", "M"}
    assert set(report["player"]["test"]["differences"]) == {"M - B0", "M - KD", "M - ACS"}
    # The version that was frozen is the version that was scored.
    reproduced = {key: value for key, value in report["checks"].items() if "reproduces" in key}
    assert len(reproduced) == 3 and all(reproduced.values())
    assert report["training_run"] == trained.metrics["environment"]


def test_evaluation_refuses_a_version_trained_on_another_build(trained, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    other = write(
        *build(model_dataset(tmp_path / "vct", test_season_differs=True).write()), tmp_path / "n"
    )
    assert other["revision"] != trained.build["revision"]
    with pytest.raises(SystemExit, match="another build"):
        evaluate.main(
            ["--version", trained.version, "--data-dir", str(tmp_path / "n")]
            + ["--artifacts", str(trained.artifacts), "--output", str(tmp_path / "e.json")]
        )
    assert not (tmp_path / "e.json").exists()


@pytest.mark.parametrize(
    "round_name, player_name",
    [
        ("xgboost_depth5__economy_routed__2021-2024", "xgboost__2023-2024"),
        ("xgboost_depth3__economy_nan__2023-2024", "xgboost__2021-2024"),
        ("logistic__economy_nan__2021-2024", "conservative__2021-2024"),
        ("logistic__base__2023-2024", "kd_only__2021-2024"),
    ],
)
def test_whichever_candidate_wins_can_be_released_and_evaluated(
    trained, tmp_path, monkeypatch, round_name, player_name
):
    monkeypatch.chdir(tmp_path)
    directory = forced_version(trained, tmp_path / "artifacts", round_name, player_name)
    bundle, manifest = load_bundle(directory)
    assert manifest["source_revision"] == trained.build["revision"]
    metrics = json.loads((directory / "metrics.json").read_text())
    schema = json.loads((directory / "feature-schema.json").read_text())
    assert (metrics["round"]["selected"], metrics["player"]["selected"]) == (
        round_name,
        player_name,
    )
    assert (bundle["round_model"].fallback is not None) == ("economy_routed" in round_name)
    assert schema["round_request"]["economy"]["used_by_the_selected_model"] == (
        "__base__" not in round_name
    )
    predictions = pd.read_parquet(directory / "round-predictions.parquet")
    assert len(predictions) == trained.build["rows"]["rounds"]
    assert predictions.probability.between(0, 1, inclusive="neither").all()
    assert metrics["round"]["max_swap_error"] < 1e-9
    with (directory / "player-predictions.jsonl").open() as handle:
        records = [json.loads(line) for line in handle]
    assert len(records) == trained.build["rows"]["game_players"]
    inputs = schema["player_selected"]["num"]
    marked = [record for record in records if record["missing_inputs"]]
    assert bool(marked) == bool({"ADR", "ClutchRate"} & set(inputs))
    for record in records:
        assert set(record["missing_inputs"]) <= set(inputs)
        assert set(record["unseen_categories"]) <= set(schema["player_selected"]["cat"])
        explanation = record["explanation"]
        total = (
            explanation["base_log_odds"]
            + sum(term["contribution"] for term in explanation["top"])
            + explanation["other_contribution"]
        )
        assert total == pytest.approx(explanation["raw_log_odds"], abs=2e-5)
        # The effect of an input the row does not have is never under the input's own name,
        # and a tree model names an absence only where there is one.
        for term in explanation["top"]:
            name = term["feature"].removeprefix("numeric__")
            if name in record["missing_inputs"]:
                assert term["contribution"] == 0
            if "xgboost" in player_name and name.startswith("missingindicator_"):
                assert name.removeprefix("missingindicator_") in record["missing_inputs"]
    if player_name == "xgboost__2021-2024":
        # Enough rows for the trees to split: an absence shows up among the top terms.
        named = {term["feature"] for record in marked for term in record["explanation"]["top"]}
        assert any(name.startswith("numeric__missingindicator_") for name in named)
    counts = metrics["player"]["rows_by_split"]
    assert sum(split["with_a_missing_model_input"] for split in counts.values()) == len(marked)
    assert sum(split["with_an_unseen_category"] for split in counts.values()) == sum(
        bool(record["unseen_categories"]) for record in records
    )

    output = tmp_path / "evaluation.json"
    evaluate.main(
        ["--version", directory.name, "--data-dir", str(trained.normalized)]
        + ["--artifacts", str(tmp_path / "artifacts"), "--output", str(output)]
        + ["--figure", str(tmp_path / "calibration.png"), "--resamples", "5"]
    )
    report = json.loads(output.read_text())
    assert all(value for key, value in report["checks"].items() if "reproduces" in key)
    economy = "base" if "__base__" in round_name else round_name.split("__")[1]
    assert report["definitions"]["B2"].startswith(f"logistic__{economy}__")
    if "xgboost" in round_name:
        ranked = [item["feature"] for item in report["round_shap"]["ranking"]]
        assert set(ranked) == set(ROUND_CAT + ROUND_NUM + ROUND_ECONOMY)
    else:
        assert report["round_shap"] is None
