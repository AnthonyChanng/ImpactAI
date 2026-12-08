"""M3: evaluate the frozen round model against stronger baselines on the unchanged held-out split.

Protocol, fixed before any test outcome is read:

- Splits are the supplied chronological MatchID splits. Nothing is re-split or re-sampled.
- Models, all predicting P(Team1 wins the round):
  - B0: constant 0.5. Training sees every round from both teams' perspectives (as ml/train.py
    does), so the training prior is exactly 0.5. The unbalanced Team1 training win rate is
    reported separately as an asymmetric reference, not as B0.
  - B1: one-feature logistic regression on the buy-type difference (Team1 level minus Team2
    level, eco=0 < semi-eco=1 < semi-buy=2 < full-buy=3).
  - B2: logistic regression on the same standardized features as the round model.
  - M: the active, frozen calibrated XGBoost round model, loaded from its checked bundle.
- B1 and B2 follow M's recipe: fit on train with both perspectives, then fit one temperature on
  the second half of validation series.
- Diagnostics that inform decisions (buy-type timing, bank quality, ablations) use train or
  validation only. The test period is read once, for the final metrics.
- Uncertainty: 1,000 paired series-cluster bootstrap resamples. Maps in one series are
  correlated, so whole series are resampled, and every model is scored on the same resample.
"""

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.special import expit, logit
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score

from ml.explainability.explain import explain
from ml.features.build import ROUND_CAT, ROUND_NUM, round_features, swap_round
from ml.models.inference import artifact_directory, load_bundle, probabilities
from ml.preprocessing.audit import FILES, load_data
from ml.train import SEED, pipeline

BUY_LEVELS = {"eco": 0, "semi-eco": 1, "semi-buy": 2, "full-buy": 3}
BUY_COLUMNS = ("Team1BuyType_ObservedTimingUnknown", "Team2BuyType_ObservedTimingUnknown")
BANK_COLUMNS = ("Team1Bank_ObservedTimingUnknown", "Team2Bank_ObservedTimingUnknown")
# Five players can hold at most 9,000 credits each.
MAX_TEAM_BANK = 45_000
ABLATION_GROUPS = {
    "score state": ["Team1_PreScore", "Team2_PreScore", "ScoreDiff"],
    "previous-round winner": ["PreviousWin"],
    "round number/phase": ["RoundNumber", "Phase"],
    "map": ["Map"],
    "patch": ["Patch"],
    "side": ["Team1_Side"],
}
SELECTED_ROUND_CONFIG = {"xgboost_depth5": dict(kind="xgboost", depth=5)}
METRICS = ["log_loss", "brier", "roc_auc", "accuracy", "ece"]
LOWER_IS_BETTER = {"log_loss", "brier", "ece"}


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
    """Probability metrics; accuracy predicts Team1 when p >= 0.5, as ml/evaluation does."""
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return {
        "log_loss": float(log_loss(y, p, sample_weight=weights, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p, sample_weight=weights)),
        "roc_auc": float(roc_auc_score(y, p, sample_weight=weights)),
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

    def interval(values):
        return [float(v) for v in np.quantile(values, [0.025, 0.975])]

    models = {
        name: {m: {"estimate": point[name][m], "ci95": interval(draws[name][m])} for m in METRICS}
        for name in predictions
    }
    differences = {}
    for a, b in pairs:
        entry = {}
        for m in METRICS:
            delta = np.asarray(draws[a][m]) - np.asarray(draws[b][m])
            low, high = interval(delta)
            better = high < 0 if m in LOWER_IS_BETTER else low > 0
            worse = low > 0 if m in LOWER_IS_BETTER else high < 0
            entry[m] = {
                "estimate": point[a][m] - point[b][m],
                "ci95": [low, high],
                "verdict": f"{a} better"
                if better
                else f"{b} better"
                if worse
                else "no clear difference",
            }
        differences[f"{a} - {b}"] = entry
    return {
        "clusters": len(uniques),
        "resamples": resamples,
        "models": models,
        "differences": differences,
    }


def buy_type_difference(rounds):
    """Team1 buy level minus Team2 buy level. Unknown labels fail instead of silently imputing."""
    levels = []
    for column in BUY_COLUMNS:
        mapped = rounds[column].map(BUY_LEVELS)
        if mapped.isna().any():
            bad = sorted(rounds.loc[mapped.isna(), column].astype(str).unique())
            raise ValueError(f"{column}: unknown buy types {bad}")
        levels.append(mapped)
    return pd.DataFrame({"BuyTypeDiff": levels[0] - levels[1]}, index=rounds.index)


def negate_buy_difference(x):
    return x.assign(BuyTypeDiff=-x.BuyTypeDiff)


def symmetric_probabilities(model, x, swap, temperature=1.0):
    """Same averaging as ml.models.inference.probabilities, for any perspective swap."""
    p = model.predict_proba(x)[:, 1]
    p = (p + 1 - model.predict_proba(swap(x))[:, 1]) / 2
    return expit(logit(np.clip(p, 1e-6, 1 - 1e-6)) / temperature)


def fit_temperature(p, y):
    """The temperature search ml/train.py uses: bounded log-loss minimum on [0.5, 3]."""
    logits = logit(np.clip(p, 1e-6, 1 - 1e-6))
    fit = minimize_scalar(
        lambda t: log_loss(y, expit(logits / t), labels=[0, 1]), bounds=(0.5, 3), method="bounded"
    )
    return float(fit.x)


def fit_symmetric(model, x, y, train, swap):
    tx = pd.concat([x.loc[train], swap(x.loc[train])], ignore_index=True)
    ty = pd.concat([y.loc[train], 1 - y.loc[train]], ignore_index=True)
    return model.fit(tx, ty)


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


def timing_diagnostics(rounds, train):
    """Evidence about when the economy fields were recorded, from training rows only."""
    r = rounds.loc[train].sort_values(["GameID", "RoundNumber"])
    diff = buy_type_difference(r).BuyTypeDiff
    previous = r.groupby("GameID").Team1_RoundWon.shift(1)
    following = r.groupby("GameID").Team1_RoundWon.shift(-1)
    has_previous, has_next = previous.notna(), following.notna()
    pistol = r.RoundNumber.isin([1, 13])
    both_eco = r[BUY_COLUMNS[0]].eq("eco") & r[BUY_COLUMNS[1]].eq("eco")
    banks = r[list(BANK_COLUMNS)]
    bank_diff = (banks.iloc[:, 0] - banks.iloc[:, 1]).fillna(0)
    return {
        "rows": int(len(r)),
        "buy_type_diff_auc": {
            "current_round_winner": float(roc_auc_score(r.Team1_RoundWon, diff)),
            "previous_round_winner": float(
                roc_auc_score(previous[has_previous], diff[has_previous])
            ),
            "next_round_winner": float(roc_auc_score(following[has_next], diff[has_next])),
        },
        "pistol_rounds": int(pistol.sum()),
        "pistol_rounds_both_eco_share": float(both_eco[pistol].mean()),
        "bank_diff_auc_current_round_winner": float(roc_auc_score(r.Team1_RoundWon, bank_diff)),
        "bank_values_above_team_maximum": int((banks > MAX_TEAM_BANK).sum().sum()),
        "bank_max": float(np.nanmax(banks.to_numpy())),
    }


def split_ranges(rounds):
    out = {}
    for split in ["train", "validation", "test"]:
        part = rounds[rounds.Split.eq(split)]
        out[split] = {
            "first": part.Date.min().isoformat(),
            "last": part.Date.max().isoformat(),
            "series": int(part.MatchID.nunique()),
            "games": int(part.GameID.nunique()),
            "rounds": int(len(part)),
            "team1_win_rate": float(part.Team1_RoundWon.mean()),
        }
    return out


def environment(data_dir, argv):
    def run(*cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    return {
        "command": shlex.join(["python", "-m", "ml.evaluate", *argv]),
        "git_sha": run("git", "rev-parse", "HEAD"),
        "git_dirty": bool(run("git", "status", "--porcelain", "--untracked-files=no")),
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "hardware": {
            "machine": platform.machine(),
            "cpu": run("sysctl", "-n", "machdep.cpu.brand_string") or platform.processor(),
            "memory_bytes": int(run("sysctl", "-n", "hw.memsize") or 0) or None,
            "os": platform.platform(),
        },
        "python": sys.version.split()[0],
        "packages": {
            name: importlib.metadata.version(name)
            for name in ["numpy", "pandas", "scikit-learn", "xgboost", "shap", "scipy"]
        },
        "data": {
            "directory": str(data_dir),
            "sha256": {
                f: hashlib.sha256((data_dir / f).read_bytes()).hexdigest() for f in FILES.values()
            },
        },
    }


def save_reliability_plot(bins_by_model, path):
    os.environ.setdefault("MPLCONFIGDIR", str(Path(".cache/matplotlib").resolve()))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(5.5, 5), constrained_layout=True)
    ax.plot([0, 1], [0, 1], "--", color="grey", label="Perfect calibration")
    styles = {"B0": "s", "B1": "^", "B2": "D", "M": "o"}
    for name, bins in bins_by_model.items():
        ax.plot(
            [b["mean_predicted"] for b in bins],
            [b["observed"] for b in bins],
            marker=styles.get(name, "o"),
            label=name,
        )
    ax.set(
        title="Held-out round calibration (10 equal-width bins)",
        xlabel="Mean predicted P(Team1 wins)",
        ylabel="Observed Team1 win rate",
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
    parser.add_argument("--data-dir", type=Path, default=Path("data/source"))
    parser.add_argument("--artifacts", type=Path, default=Path("ml/artifacts"))
    parser.add_argument("--output", type=Path, default=Path("docs/baseline-evaluation.json"))
    parser.add_argument("--figure", type=Path, default=Path("docs/figures/calibration.png"))
    parser.add_argument("--resamples", type=int, default=1000)
    args = parser.parse_args(argv)

    env = environment(args.data_dir, argv)
    rounds = load_data(args.data_dir)["rounds"]
    version = json.loads((args.artifacts / "current.json").read_text())["version"]
    directory = artifact_directory(args.artifacts, version)
    bundle, _ = load_bundle(directory)
    frozen = json.loads((directory / "metrics.json").read_text())["round"]
    if frozen["selected"] not in SELECTED_ROUND_CONFIG:
        raise ValueError(f"unexpected selected round model {frozen['selected']}")

    x = round_features(rounds)
    y = rounds.Team1_RoundWon
    train, validation, test = (rounds.Split.eq(s) for s in ["train", "validation", "test"])
    # The same selection/calibration halves ml/train.py used.
    series = (
        rounds.loc[validation, ["MatchID", "Date"]]
        .drop_duplicates()
        .sort_values(["Date", "MatchID"])
    )
    calibrate = rounds.MatchID.isin(series.MatchID.iloc[len(series) // 2 :])

    print("Timing diagnostics (train only)", flush=True)
    timing = timing_diagnostics(rounds, train)

    print("B1: buy-type difference", flush=True)
    econ = buy_type_difference(rounds)
    b1 = fit_symmetric(
        LogisticRegression(max_iter=600, random_state=SEED), econ, y, train, negate_buy_difference
    )
    b1_temperature = fit_temperature(
        symmetric_probabilities(b1, econ.loc[calibrate], negate_buy_difference), y.loc[calibrate]
    )

    print("B2: logistic regression on the round features", flush=True)
    b2 = fit_symmetric(pipeline(ROUND_CAT, ROUND_NUM), x, y, train, swap_round)
    b2_temperature = fit_temperature(
        probabilities(b2, x.loc[calibrate], True), y.loc[calibrate].to_numpy()
    )

    print("Ablations on validation", flush=True)
    config = SELECTED_ROUND_CONFIG[frozen["selected"]]
    yv = y.loc[validation].to_numpy()
    frozen_validation = probabilities(bundle["round_model"], x.loc[validation], True)
    full = fit_symmetric(pipeline(ROUND_CAT, ROUND_NUM, **config), x, y, train, swap_round)
    full_validation = probabilities(full, x.loc[validation], True)
    ablations = {"none (full model)": score(yv, full_validation)}
    for group, columns in ABLATION_GROUPS.items():
        print(f"  without {group}", flush=True)
        cat = [c for c in ROUND_CAT if c not in columns]
        num = [c for c in ROUND_NUM if c not in columns]
        model = fit_symmetric(pipeline(cat, num, **config), x, y, train, swap_round)
        ablations[group] = score(yv, probabilities(model, x.loc[validation], True))
    base = ablations["none (full model)"]
    ablation_table = [
        {
            "removed": group,
            "validation_log_loss": s["log_loss"],
            "delta_log_loss": s["log_loss"] - base["log_loss"],
            "validation_roc_auc": s["roc_auc"],
            "delta_roc_auc": s["roc_auc"] - base["roc_auc"],
        }
        for group, s in ablations.items()
    ]

    # Everything above used train or validation only. Test outcomes are read from here on.
    print("Scoring the test period", flush=True)
    yt = y.loc[test].to_numpy()
    xt = x.loc[test]
    m_test = probabilities(bundle["round_model"], xt, True, bundle["round_temperature"])
    predictions = {
        "B0": np.full(len(yt), 0.5),
        "B1": symmetric_probabilities(b1, econ.loc[test], negate_buy_difference, b1_temperature),
        "B2": probabilities(b2, xt, True, b2_temperature),
        "M": m_test,
    }
    b2_uncalibrated = score(yt, probabilities(b2, xt, True))
    team1_rate = float(y.loc[train].mean())
    asymmetric_reference = score(yt, np.full(len(yt), team1_rate))

    print(f"Bootstrap: {args.resamples} paired series resamples", flush=True)
    boot = paired_bootstrap(
        rounds.loc[test, "MatchID"].to_numpy(),
        yt,
        predictions,
        pairs=[("M", "B0"), ("M", "B1"), ("M", "B2")],
        resamples=args.resamples,
    )

    print("TreeSHAP on the test period", flush=True)
    values, _, names, method = explain(bundle["round_model"], xt)
    shap_ranking = grouped_mean_abs(np.asarray(values), names, ROUND_CAT + ROUND_NUM)

    reliability = {name: reliability_bins(yt, p) for name, p in predictions.items()}
    save_reliability_plot(reliability, args.figure)

    checks = {
        "m_test_log_loss": boot["models"]["M"]["log_loss"]["estimate"],
        "frozen_test_log_loss": frozen["test_selected"]["log_loss"],
        "m_reproduces_frozen_artifact": abs(
            boot["models"]["M"]["log_loss"]["estimate"] - frozen["test_selected"]["log_loss"]
        )
        < 1e-9,
        "b2_uncalibrated_test_log_loss": b2_uncalibrated["log_loss"],
        "frozen_logistic_uncalibrated_test_log_loss": frozen[
            "test_predeclared_models_uncalibrated"
        ]["logistic"]["log_loss"],
        "retrained_full_vs_frozen_max_abs_validation_diff": float(
            np.max(np.abs(full_validation - frozen_validation))
        ),
    }
    checks["b2_reproduces_frozen_logistic"] = (
        abs(
            checks["b2_uncalibrated_test_log_loss"]
            - checks["frozen_logistic_uncalibrated_test_log_loss"]
        )
        < 1e-9
    )

    report = {
        "protocol": __doc__.strip(),
        "environment": env,
        "artifact_version": version,
        "splits": split_ranges(rounds),
        "definitions": {
            "B0": "constant 0.5; the perspective-balanced training prior",
            "B1": "logistic regression on BuyTypeDiff (eco=0, semi-eco=1, semi-buy=2, full-buy=3), "
            "both perspectives, temperature on the second half of validation series",
            "B2": "logistic regression (C=0.3) on ROUND_CAT + ROUND_NUM, standardized, both "
            "perspectives, temperature on the second half of validation series",
            "M": f"frozen {frozen['selected']} from {version}, temperature {bundle['round_temperature']}",
            "ece": "10 equal-width bins, weighted by bin size",
            "accuracy": "predict Team1 when p >= 0.5; B0 therefore always predicts Team1",
        },
        "temperatures": {
            "B1": b1_temperature,
            "B2": b2_temperature,
            "M": bundle["round_temperature"],
        },
        "b1_coefficient": float(b1.coef_[0][0]),
        "timing_diagnostics_train": timing,
        "test": boot,
        "test_b2_uncalibrated": b2_uncalibrated,
        "test_asymmetric_team1_rate_reference": {"p": team1_rate, **asymmetric_reference},
        "ablation_validation": ablation_table,
        "shap": {"method": method, "rows": int(len(xt)), "ranking": shap_ranking},
        "reliability_test": reliability,
        "checks": checks,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"checks": checks, "differences": boot["differences"]}, indent=2))
    if not (checks["m_reproduces_frozen_artifact"] and checks["b2_reproduces_frozen_logistic"]):
        raise SystemExit("Reproduction check failed; see checks in the output JSON")


if __name__ == "__main__":
    main()
