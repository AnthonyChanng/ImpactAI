"""Artificial fixtures check the M3 evaluation arithmetic; they are not evaluation data."""

import math

import numpy as np
import pandas as pd
import pytest

from ml.evaluate import (
    BUY_COLUMNS,
    buy_type_difference,
    cluster_weights,
    expected_calibration_error,
    grouped_mean_abs,
    negate_buy_difference,
    original_feature,
    paired_bootstrap,
    reliability_bins,
    score,
)
from ml.features.build import ROUND_CAT, ROUND_NUM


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


def test_buy_type_difference_orders_levels_and_swaps_sign():
    rounds = pd.DataFrame(
        {
            BUY_COLUMNS[0]: ["full-buy", "eco", "semi-buy"],
            BUY_COLUMNS[1]: ["eco", "semi-eco", "semi-buy"],
        }
    )
    diff = buy_type_difference(rounds)
    assert diff.BuyTypeDiff.tolist() == [3, -1, 0]
    assert negate_buy_difference(diff).BuyTypeDiff.tolist() == [-3, 1, 0]


def test_buy_type_difference_rejects_unknown_labels():
    rounds = pd.DataFrame({BUY_COLUMNS[0]: ["full-buy"], BUY_COLUMNS[1]: ["force"]})
    with pytest.raises(ValueError, match="unknown buy types"):
        buy_type_difference(rounds)


def test_transformed_names_map_to_their_input_feature():
    features = ROUND_CAT + ROUND_NUM
    assert original_feature("category__Team1_Side_attack", features) == "Team1_Side"
    assert original_feature("numeric__Team1_PreScore", features) == "Team1_PreScore"
    assert original_feature("category__Patch_Patch 3.12", features) == "Patch"
    assert original_feature("numeric__missingindicator_PreviousWin", features) == "PreviousWin"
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
