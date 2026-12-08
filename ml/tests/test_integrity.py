"""Checks on the real build in data/normalized and the model version trained on it.

Marked `dataset`: they need the build and a trained version, and they read the test season, so
they are run only after the run that scores it.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.special import expit

from ml.features.build import (
    ECONOMY_VALUES,
    ROUND_CAT,
    ROUND_ECONOMY,
    ROUND_NUM,
    player_features,
    round_inputs,
    swap_round,
)
from ml.models.context import ContextIndex
from ml.models.inference import load_bundle, probabilities
from ml.preprocessing.dataset import check_frames, load_frames
from ml.train import pipeline

pytestmark = pytest.mark.dataset


@pytest.fixture(scope="module")
def build():
    return load_frames(Path("data/normalized"))


@pytest.fixture(scope="module")
def frames(build):
    return build[0]


@pytest.fixture(scope="module")
def version(build):
    """The newest model version trained on this build. The release pointer, current.json, is
    not asked: it names a version only once that version has been activated."""
    trained = [
        directory
        for directory in Path("ml/artifacts").glob("v1-*")
        if json.loads((directory / "manifest.json").read_text()).get("source_revision")
        == build[1]["revision"]
    ]
    if not trained:
        pytest.skip("No model version has been trained on this build")
    return max(trained, key=lambda directory: directory.stat().st_mtime)


@pytest.fixture(scope="module")
def bundle(version):
    return load_bundle(version)[0]


def test_frames_hold_the_whole_build_in_one_order(build):
    frames, report = build
    audit = check_frames(frames, report)
    assert audit["errors"] == []
    assert audit["counts"] == {
        "games": report["rows"]["games"],
        "players": report["rows"]["game_players"],
        "rounds": report["rows"]["rounds"],
    }
    assert audit["series"] == report["rows"]["matches"]
    assert audit["source_revision"] == report["revision"]
    games = frames["games"]
    assert games.groupby("Split").Season.unique().map(sorted).to_dict() == {
        "train": [2021, 2022, 2023, 2024],
        "validation": [2025],
        "test": [2026],
    }
    # Order of play never runs back across a season, so no split sees a later one.
    assert games.sort_values("Sequence").Season.is_monotonic_increasing


def test_round_allowlist_and_future_independence(frames):
    r = frames["rounds"].iloc[:50].copy()
    x = round_inputs(r)
    assert list(x) == ROUND_CAT + ROUND_NUM + ROUND_ECONOMY
    mutated = r.copy()
    idx = mutated.index[5]
    mutated.loc[idx, "Team1_RoundWon"] = 1 - mutated.loc[idx, "Team1_RoundWon"]
    later = mutated.index[6:]
    mutated.loc[later, ECONOMY_VALUES] = 99_999
    mutated["WinType_POST_ROUND"] = "elim"
    changed = round_inputs(mutated)
    # A round's inputs do not move with its own result or with anything after it.
    pd.testing.assert_frame_equal(x.loc[:idx], changed.loc[:idx])
    assert not any("POST" in c or "Won" in c or "ID" in c for c in x)


def test_frame_checks_reject_corruption_and_split_leakage(build):
    frames, report = build
    corrupt = {name: frame.copy() for name, frame in frames.items()}
    corrupt["rounds"].loc[0, "Team1_PreScore"] += 1
    corrupt["players"].loc[0, "Split"] = "validation"
    errors = check_frames(corrupt, report)["errors"]
    assert "team 1 pre-score is not the earlier rounds" in errors
    assert "players: series in two splits" in errors


def test_swapping_is_involution_and_model_is_complementary(frames, bundle):
    x = round_inputs(frames["rounds"].iloc[:1000])
    pd.testing.assert_frame_equal(x, swap_round(swap_round(x)))
    a = probabilities(bundle["round_model"], x, True, bundle["round_temperature"])
    b = probabilities(bundle["round_model"], swap_round(x), True, bundle["round_temperature"])
    np.testing.assert_allclose(a + b, 1, atol=1e-6)
    # The same holds for what the endpoint sends: no economy columns at all.
    bare = x[ROUND_CAT + ROUND_NUM]
    a = probabilities(bundle["round_model"], bare, True, bundle["round_temperature"])
    b = probabilities(bundle["round_model"], swap_round(bare), True, bundle["round_temperature"])
    np.testing.assert_allclose(a + b, 1, atol=1e-6)


def test_train_only_context_and_unknown_fallback(frames):
    p = player_features(frames["players"])
    train = p[p.Split == "train"].iloc[:3000]
    model = ContextIndex().fit(train)
    original = model.mean.copy()
    unknown = p.iloc[:1].copy()
    unknown["Agent"] = "unseen_agent"
    unknown["ADR"] = 9999
    out = model.transform(unknown)[0]
    assert out["peer_level"] == "global"
    assert out["peer_count"] == len(train)
    assert 0 <= out["score"] <= 100
    np.testing.assert_array_equal(model.mean, original)


def test_seeded_training_reproducibility_and_schema(frames):
    r = frames["rounds"].iloc[:1500]
    x = round_inputs(r)
    columns = ROUND_NUM + ROUND_ECONOMY
    a = pipeline(ROUND_CAT, columns, "xgboost", native_missing=True).fit(x, r.Team1_RoundWon)
    b = pipeline(ROUND_CAT, columns, "xgboost", native_missing=True).fit(x, r.Team1_RoundWon)
    np.testing.assert_array_equal(a.predict_proba(x), b.predict_proba(x))
    with pytest.raises((ValueError, KeyError)):
        a.predict_proba(x.drop(columns=["ScoreDiff"]))


def test_explanations_add_up_and_the_index_is_the_mean_of_what_is_present(version):
    with (version / "player-predictions.jsonl").open() as handle:
        rows = [json.loads(line) for _, line in zip(range(2000), handle)]
    assert any(row["missing_components"] for row in rows)
    for row in rows:
        ex = row["explanation"]
        total = (
            ex["base_log_odds"]
            + sum(term["contribution"] for term in ex["top"])
            + ex["other_contribution"]
        )
        # Every number in a record is rounded to six decimals.
        assert total == pytest.approx(ex["raw_log_odds"], abs=2e-5)
        assert expit(total / ex["temperature"]) == pytest.approx(
            row["association_probability"], abs=2e-5
        )
        z = [item["z"] for item in row["components"].values()]
        assert row["score"] == pytest.approx(np.clip(50 + 15 * np.mean(z), 0, 100), abs=1e-4)
        assert not set(row["components"]) & set(row["missing_components"])
