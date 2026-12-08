"""Rebuild stage 4: the selected models against real baselines on the 2026 test season.

Protocol. Every choice below was fixed in the committed selection record before a test row was
read; this script reads the test season and changes none of them.

- Round models, all predicting P(Team 1 wins the round):
  - B0: constant 0.5. Training shows every round from both teams' side, so the training prior is
    exactly 0.5.
  - B1: logistic regression on one input, the buy-class difference (Team 1's level minus Team
    2's; eco 0, semi-eco 1, semi-buy 2, full-buy 3, from loadout value). It is fitted on the
    rounds of M's training scope that have economy. A round without economy gives it nothing to
    look at, so there it predicts 0.5, as B0 does.
  - B2: logistic regression with M's inputs, M's training scope and M's treatment of missing
    economy. It is the declared logistic candidate of that combination.
  - M: the selected round model, loaded from its checked version directory.
- B1 and B2 follow M's recipe: both teams' side of every training round, then one temperature
  fitted on the second half of the validation series.
- Two populations, reported separately: test rounds that have economy, and all test rounds.
- Player model: the selected candidate against the declared K/D-only and ACS-only candidates of
  the same training scope, each with its own temperature, and a constant 0.5.
- Uncertainty: 1,000 paired series-cluster bootstrap resamples. Maps of one series share two
  teams, so whole series are resampled and every model is scored on the same resample.
"""

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score

from ml.candidates import player_candidates, round_candidates, round_columns
from ml.explainability.explain import explain
from ml.features.build import (
    has_economy,
    player_features,
    round_inputs,
    scoreboard_controls,
    swap_round,
)
from ml.models.inference import artifact_directory, load_bundle, probabilities
from ml.models.round import with_economy
from ml.preprocessing.dataset import load_frames
from ml.train import (
    SEED,
    fit_player_models,
    fit_round_models,
    fit_temperature,
    run_environment,
    training_rows,
    validation_halves,
)

METRICS = ["log_loss", "brier", "roc_auc", "accuracy", "ece"]
LOWER_IS_BETTER = {"log_loss", "brier", "ece"}
# A recomputed number must match the one frozen in the version directory this closely.
REPRODUCED = 1e-9


def expected_calibration_error(y, p, bins=10, weights=None):
    """Weighted mean |observed rate - mean prediction| over equal-width probability bins.

    Bin b covers [b/bins, (b+1)/bins); a prediction of exactly 1.0 falls in the last bin.
    """
    y, p = np.asarray(y, float), np.asarray(p, float)
    w = np.ones_like(p) if weights is None else np.asarray(weights, float)
    index = np.minimum((p * bins).astype(int), bins - 1)
    total = w.sum()
    count = np.bincount(index, weights=w, minlength=bins)
    predicted = np.bincount(index, weights=w * p, minlength=bins)
    observed = np.bincount(index, weights=w * y, minlength=bins)
    used = count > 0
    gaps = np.abs(observed[used] - predicted[used])  # = count * |mean y - mean p|
    return float(gaps.sum() / total)


def reliability_bins(y, p, bins=10):
    y, p = np.asarray(y, float), np.asarray(p, float)
    index = np.minimum((p * bins).astype(int), bins - 1)
    out = []
    for b in range(bins):
        mask = index == b
        if mask.any():
            out.append(
                {
                    "bin": [b / bins, (b + 1) / bins],
                    "n": int(mask.sum()),
                    "mean_predicted": float(p[mask].mean()),
                    "observed": float(y[mask].mean()),
                }
            )
    return out


def score(y, p, weights=None):
    """Probability metrics; accuracy predicts the positive class when p >= 0.5.

    ROC AUC needs both outcomes. Where the rows, or the weights of a resample, hold only one,
    it is NaN.
    """
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    w = np.ones(len(p)) if weights is None else np.asarray(weights, float)
    positive = w[np.asarray(y) == 1].sum()
    both = 0 < positive < w.sum()
    return {
        "log_loss": float(log_loss(y, p, sample_weight=weights, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p, sample_weight=weights)),
        "roc_auc": float(roc_auc_score(y, p, sample_weight=weights)) if both else float("nan"),
        "accuracy": float(accuracy_score(y, p >= 0.5, sample_weight=weights)),
        "ece": expected_calibration_error(y, p, weights=weights),
    }


def cluster_weights(codes, n_clusters, rng):
    """One bootstrap resample as row weights: each row counts as often as its cluster was drawn."""
    draws = np.bincount(rng.integers(0, n_clusters, n_clusters), minlength=n_clusters)
    return draws[codes]


def paired_bootstrap(groups, y, predictions, pairs, resamples=1000, seed=SEED):
    """Percentile 95% intervals for each model's metrics and for paired differences.

    Every model is scored on the same resampled series, so differences keep their pairing.
    """
    codes, uniques = pd.factorize(pd.Series(groups), sort=True)
    rng = np.random.default_rng(seed)
    draws = {name: {m: [] for m in METRICS} for name in predictions}
    for _ in range(resamples):
        w = cluster_weights(codes, len(uniques), rng)
        for name, p in predictions.items():
            for metric, value in score(y, p, w).items():
                draws[name][metric].append(value)
    point = {name: score(y, p) for name, p in predictions.items()}

    def number(value):
        return None if np.isnan(value) else float(value)

    def interval(values):
        values = np.asarray(values, float)
        values = values[~np.isnan(values)]
        if not len(values):
            return [None, None]
        return [float(v) for v in np.quantile(values, [0.025, 0.975])]

    models = {
        name: {
            m: {"estimate": number(point[name][m]), "ci95": interval(draws[name][m])}
            for m in METRICS
        }
        for name in predictions
    }
    differences = {}
    for a, b in pairs:
        entry = {}
        for m in METRICS:
            low, high = interval(np.asarray(draws[a][m]) - np.asarray(draws[b][m]))
            if low is None:
                verdict = "undefined"
            elif high < 0 if m in LOWER_IS_BETTER else low > 0:
                verdict = f"{a} better"
            elif low > 0 if m in LOWER_IS_BETTER else high < 0:
                verdict = f"{b} better"
            else:
                verdict = "no clear difference"
            entry[m] = {
                "estimate": number(point[a][m] - point[b][m]),
                "ci95": [low, high],
                "verdict": verdict,
            }
        differences[f"{a} - {b}"] = entry
    first = next(iter(predictions))
    return {
        "rows": int(len(y)),
        "clusters": len(uniques),
        "resamples": resamples,
        # Resamples that drew one outcome only: ROC AUC intervals leave them out.
        "resamples_with_one_outcome": int(np.isnan(draws[first]["roc_auc"]).sum()),
        "models": models,
        "differences": differences,
    }


class BuyClassBaseline:
    """B1: one input, the buy-class difference. 0.5 where a round has no economy."""

    def fit(self, x, y, rows):
        rows = rows & has_economy(x)
        diff = x.loc[rows, ["BuyClassDiff"]]
        # Both teams' side of every round, as every round model here is trained.
        tx = pd.concat([diff, -diff], ignore_index=True)
        ty = pd.concat([y.loc[rows], 1 - y.loc[rows]], ignore_index=True)
        self.model = LogisticRegression(max_iter=600, random_state=SEED).fit(tx, ty)
        self.training_rounds = int(rows.sum())
        return self

    def predict_proba(self, x):
        x = with_economy(x)
        known = has_economy(x).to_numpy()
        p = np.full(len(x), 0.5)
        if known.any():
            p[known] = self.model.predict_proba(x.loc[known, ["BuyClassDiff"]])[:, 1]
        return np.column_stack([1 - p, p])


def original_feature(name, features):
    """Map a transformed column name, such as category__Map_Ascent, to its input feature."""
    stem = name.split("__", 1)[-1].removeprefix("missingindicator_")
    matches = [f for f in features if stem == f or stem.startswith(f + "_")]
    if not matches:
        raise ValueError(f"cannot map transformed feature {name}")
    return max(matches, key=len)


def grouped_mean_abs(values, names, features):
    """Mean |contribution| per input feature, summing one-hot columns before the absolute value."""
    owners = [original_feature(n, features) for n in names]
    totals = {f: np.zeros(values.shape[0]) for f in features if f in owners}
    for j, owner in enumerate(owners):
        totals[owner] += values[:, j]
    ranked = sorted(
        ((f, float(np.abs(v).mean())) for f, v in totals.items()), key=lambda item: -item[1]
    )
    return [{"feature": f, "mean_abs_shap": v} for f, v in ranked]


def save_reliability_plot(panels, path):
    """One panel per population: {title: {model: bins}}."""
    os.environ.setdefault("MPLCONFIGDIR", str(Path(".cache/matplotlib").resolve()))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(
        1, len(panels), figsize=(5.5 * len(panels), 5), constrained_layout=True, squeeze=False
    )
    styles = {"B0": "s", "B1": "^", "B2": "D", "M": "o"}
    for ax, (title, bins_by_model) in zip(axes[0], panels.items()):
        ax.plot([0, 1], [0, 1], "--", color="grey", label="Perfect calibration")
        for name, bins in bins_by_model.items():
            ax.plot(
                [b["mean_predicted"] for b in bins],
                [b["observed"] for b in bins],
                marker=styles.get(name, "o"),
                label=name,
            )
        ax.set(
            title=title,
            xlabel="Mean predicted P(Team 1 wins the round)",
            ylabel="Observed Team 1 win rate",
            xlim=(0, 1),
            ylim=(0, 1),
        )
        ax.legend(loc="upper left")
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", required=True, help="The model version to evaluate.")
    parser.add_argument("--data-dir", type=Path, default=Path("data/normalized"))
    parser.add_argument("--artifacts", type=Path, default=Path("ml/artifacts"))
    parser.add_argument("--output", type=Path, default=Path("docs/vct-model-evaluation.json"))
    parser.add_argument(
        "--figure", type=Path, default=Path("docs/figures/vct-round-calibration.png")
    )
    parser.add_argument("--resamples", type=int, default=1000)
    args = parser.parse_args(argv)

    environment = run_environment(shlex.join(["python", "-m", "ml.evaluate", *argv]))
    directory = artifact_directory(args.artifacts, args.version)
    bundle, manifest = load_bundle(directory)
    frozen = json.loads((directory / "metrics.json").read_text())
    frames, build = load_frames(args.data_dir)
    if manifest.get("source_revision") != build["revision"]:
        raise SystemExit("The model version was trained on another build of the data")
    players, rounds = frames["players"], frames["rounds"]

    # Round models.
    x, y = round_inputs(rounds), rounds.Team1_RoundWon
    test = rounds.Split.eq("test")
    _, calibrate, _, _ = validation_halves(rounds)
    economy = has_economy(x)
    selected = frozen["round"]["selected"]
    spec = round_candidates()[selected]
    scope = spec["scope"]

    print("B1: buy-class difference", flush=True)
    b1 = BuyClassBaseline().fit(x, y, training_rows(rounds, scope))
    b1_rows = calibrate & economy
    b1_temperature = fit_temperature(probabilities(b1, x.loc[b1_rows], True), y[b1_rows])

    b2_name = f"logistic__{spec['economy']}__{scope}"
    print(f"B2: {b2_name}", flush=True)
    b2 = fit_round_models(x, rounds, y, names=[b2_name])[b2_name]
    b2_temperature = fit_temperature(
        probabilities(b2, x.loc[calibrate], True), y[calibrate].to_numpy()
    )

    print("Scoring the test season", flush=True)
    xt, yt = x.loc[test], y[test].to_numpy()
    m = bundle["round_model"]
    round_predictions = {
        "B0": np.full(len(yt), 0.5),
        "B1": probabilities(b1, xt, True, b1_temperature),
        "B2": probabilities(b2, xt, True, b2_temperature),
        "M": probabilities(m, xt, True, bundle["round_temperature"]),
    }
    # B1 sees nothing without economy; the temperature must leave its 0.5 alone.
    assert np.allclose(round_predictions["B1"][~economy[test].to_numpy()], 0.5)
    pairs = [("M", "B0"), ("M", "B1"), ("M", "B2")]
    groups = rounds.loc[test, "MatchID"].to_numpy()
    populations = {
        "all_test_rounds": np.ones(len(yt), dtype=bool),
        "test_rounds_with_economy": economy[test].to_numpy(),
        "test_rounds_without_economy": ~economy[test].to_numpy(),
    }
    round_results, reliability = {}, {}
    for label, rows in populations.items():
        if not rows.any():
            # A season in which every round has economy, or none: say so and go on.
            round_results[label] = {"rows": 0}
            continue
        print(f"Bootstrap: {label}, {args.resamples} paired series resamples", flush=True)
        subset = {name: p[rows] for name, p in round_predictions.items()}
        round_results[label] = paired_bootstrap(
            groups[rows], yt[rows], subset, pairs, resamples=args.resamples
        )
        round_results[label]["team1_win_rate"] = float(yt[rows].mean())
        reliability[label] = {name: reliability_bins(yt[rows], p) for name, p in subset.items()}
    titles = {
        "test_rounds_with_economy": "Test rounds with economy (10 equal-width bins)",
        "all_test_rounds": "All test rounds",
    }
    save_reliability_plot(
        {title: reliability[label] for label, title in titles.items() if label in reliability},
        args.figure,
    )
    b2_uncalibrated = score(yt, probabilities(b2, xt, True))

    shap = None
    if hasattr(m.primary.named_steps["model"], "get_booster"):
        print("TreeSHAP on the test rounds the primary model predicts", flush=True)
        primary_rows = with_economy(xt)[m.uses_primary(with_economy(xt))]
        values, _, names, method = explain(m.primary, primary_rows)
        features = sum(round_columns(spec["economy"]), [])
        shap = {
            "method": method,
            "rows": int(len(primary_rows)),
            "ranking": grouped_mean_abs(np.asarray(values), names, features),
        }

    # Player models.
    print("Player baselines", flush=True)
    px = scoreboard_controls(player_features(players))
    target = players.TeamWon
    player_test = players.Split.eq("test")
    _, player_calibrate, _, _ = validation_halves(players)
    player_selected = frozen["player"]["selected"]
    player_scope = player_candidates()[player_selected]["scope"]
    baselines = {"KD": f"kd_only__{player_scope}", "ACS": f"acs_only__{player_scope}"}
    fitted = fit_player_models(px, players, target, names=baselines.values())
    pyt = target[player_test].to_numpy()
    player_predictions = {"B0": np.full(len(pyt), 0.5)}
    player_temperatures = {}
    for label, name in baselines.items():
        player_temperatures[label] = fit_temperature(
            probabilities(fitted[name], px.loc[player_calibrate]),
            target[player_calibrate].to_numpy(),
        )
        player_predictions[label] = probabilities(
            fitted[name], px.loc[player_test], temperature=player_temperatures[label]
        )
    player_predictions["M"] = probabilities(
        bundle["player_model"], px.loc[player_test], temperature=bundle["player_temperature"]
    )
    print(f"Bootstrap: player rows, {args.resamples} paired series resamples", flush=True)
    player_results = paired_bootstrap(
        players.loc[player_test, "MatchID"].to_numpy(),
        pyt,
        player_predictions,
        [("M", "B0"), ("M", "KD"), ("M", "ACS")],
        resamples=args.resamples,
    )

    # The frozen numbers were made without the clipping `score` applies, so these are too.
    def unclipped(y, p):
        return float(log_loss(y, p, labels=[0, 1]))

    checks = {
        "round_m_test_log_loss": unclipped(yt, round_predictions["M"]),
        "round_frozen_test_log_loss": frozen["round"]["test_selected"]["log_loss"],
        "b2_uncalibrated_test_log_loss": unclipped(yt, probabilities(b2, xt, True)),
        "frozen_b2_uncalibrated_test_log_loss": frozen["round"][
            "test_predeclared_models_uncalibrated"
        ][b2_name]["log_loss"],
        "player_m_test_log_loss": unclipped(pyt, player_predictions["M"]),
        "player_frozen_test_log_loss": frozen["player"]["test_selected"]["log_loss"],
    }
    checks["round_m_reproduces_frozen_version"] = (
        abs(checks["round_m_test_log_loss"] - checks["round_frozen_test_log_loss"]) < REPRODUCED
    )
    checks["b2_reproduces_frozen_candidate"] = (
        abs(
            checks["b2_uncalibrated_test_log_loss"] - checks["frozen_b2_uncalibrated_test_log_loss"]
        )
        < REPRODUCED
    )
    checks["player_m_reproduces_frozen_version"] = (
        abs(checks["player_m_test_log_loss"] - checks["player_frozen_test_log_loss"]) < REPRODUCED
    )

    report = {
        "protocol": __doc__.strip(),
        "environment": environment,
        "version": args.version,
        "source_revision": build["revision"],
        "training_run": frozen["environment"],
        "selection_record": frozen["selection_record"],
        "splits": frozen["splits"],
        "definitions": {
            "B0": "constant 0.5",
            "B1": "logistic regression on BuyClassDiff, fitted on the "
            f"{b1.training_rounds} training rounds of {scope} that have economy, both "
            "perspectives; temperature on the second half of validation rounds with economy; "
            "0.5 on a round without economy",
            "B2": f"{b2_name}: logistic regression (C=0.3) with M's inputs, scope and "
            "treatment of missing economy; temperature on the second half of validation series",
            "M": f"{selected} from {args.version}, temperature {bundle['round_temperature']}",
            "ece": "10 equal-width bins, weighted by bin size",
            "accuracy": "predict Team 1 when p >= 0.5; B0 therefore always predicts Team 1",
        },
        "temperatures": {
            "B1": b1_temperature,
            "B2": b2_temperature,
            "M": bundle["round_temperature"],
        },
        "b1_coefficient": float(b1.model.coef_[0][0]),
        "round": round_results,
        "round_b2_uncalibrated": b2_uncalibrated,
        "round_shap": shap,
        "round_reliability": reliability,
        "round_swap_error": float(
            np.max(
                np.abs(
                    round_predictions["M"][:1000]
                    + probabilities(
                        m, swap_round(xt.iloc[:1000]), True, bundle["round_temperature"]
                    )
                    - 1
                )
            )
        ),
        "player": {
            "selected": player_selected,
            "definitions": {
                "B0": "constant 0.5",
                "KD": f"{baselines['KD']}: logistic regression on kills per death",
                "ACS": f"{baselines['ACS']}: logistic regression on average combat score",
                "M": f"{player_selected}, temperature {bundle['player_temperature']}",
            },
            "temperatures": {**player_temperatures, "M": bundle["player_temperature"]},
            "test": player_results,
            "rows_by_split": frozen["player"]["rows_by_split"],
        },
        "round_rows_by_split": frozen["round"]["rows_by_split"],
        "checks": checks,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    summary = {
        "checks": checks,
        "round_differences": {k: v["differences"] for k, v in round_results.items() if v["rows"]},
        "player_differences": player_results["differences"],
    }
    print(json.dumps(summary, indent=2))
    reproduced = [value for key, value in checks.items() if "reproduces" in key]
    if not all(reproduced):
        raise SystemExit("Reproduction check failed; see checks in the output JSON")


if __name__ == "__main__":
    main()
