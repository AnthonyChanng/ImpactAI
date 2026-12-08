"""Train the predeclared candidates on the normalized VCT build and publish one model version.

Two steps, in this order:

    python -m ml.train --development     # never reads a test row; writes the selection record
    python -m ml.train                   # the one run that reads the test season

The development step trains every candidate in ml.candidates on the training seasons, selects
one per model on the first half of the validation series and fits one temperature on the second
half. It writes what it chose and every candidate's validation numbers to the selection record,
which is committed before the second step is run.

The second step repeats the selection, still without loading a test row, and refuses to go on
unless it matches the committed record. Only then does it load the test season, score it and
write the version directory.
"""

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import resource
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.special import expit, logit
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

from ml.candidates import (
    SCOPES,
    declared,
    player_candidates,
    round_candidates,
    round_columns,
)
from ml.evaluation.metrics import grouped_interval, metrics, slices
from ml.explainability.explain import explain, fold_imputed
from ml.features.build import (
    BUY_CLASS_FLOORS,
    COMPONENTS,
    ECONOMY_VALUES,
    PLAYER_CAT,
    PLAYER_NUM,
    ROUND_CAT,
    has_economy,
    player_features,
    round_inputs,
    scoreboard_controls,
    swap_round,
)
from ml.models.context import ContextIndex
from ml.models.inference import load_bundle, probabilities
from ml.models.round import RoundModel
from ml.preprocessing.dataset import FRAMES, check_frames, load_frames

SEED = 42
SELECTION = Path("ml/selection.json")
# The files a model version depends on, besides the data and the selection record. Tests,
# the evaluation script and the research modules are not among them, so editing those does not
# change the version a rerun produces.
TRAINING_CODE = (
    "ml/candidates.py",
    "ml/evaluation/metrics.py",
    "ml/explainability/explain.py",
    "ml/features/build.py",
    "ml/models/context.py",
    "ml/models/inference.py",
    "ml/models/round.py",
    "ml/preprocessing/dataset.py",
    "ml/train.py",
)
PROTOCOL = (
    "Train on the training seasons (2021-2024, or 2023-2024 for candidates of that scope). The "
    "first half of the validation series (2025, in order of play) selects one candidate per "
    "model by minimum log loss; the second half fits one temperature. Both are frozen in a "
    "committed selection record before any test row (2026) is read. The test season is then "
    "scored once. The served model is the evaluated model: nothing is refitted afterwards."
)
SCALARS = ("n", "log_loss", "brier", "roc_auc", "accuracy")
# Tolerance when the final run checks its selection against the committed record.
SAME = 1e-6


def pipeline(cat, num, kind="logistic", depth=3, native_missing=False):
    """One estimator. With `native_missing`, XGBoost receives missing numbers as NaN and learns
    which way to send them; otherwise they are replaced by the training median and a column
    says so."""
    if native_missing and kind != "xgboost":
        raise ValueError("Only XGBoost takes missing values as they are")
    numeric = (
        "passthrough"
        if native_missing
        else Pipeline(
            [
                ("impute", SimpleImputer(strategy="median", add_indicator=True)),
                ("scale", StandardScaler()),
            ]
        )
    )
    pre = ColumnTransformer(
        [
            ("category", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat),
            ("numeric", numeric, num),
        ],
        remainder="drop",
    )
    if kind == "xgboost":
        model = XGBClassifier(
            n_estimators=180,
            max_depth=depth,
            learning_rate=0.05,
            min_child_weight=30,
            subsample=1,
            colsample_bytree=1,
            reg_lambda=5,
            objective="binary:logistic",
            eval_metric="logloss",
            tree_method="hist",
            random_state=SEED,
            n_jobs=4,
        )
    elif kind == "prior":
        model = DummyClassifier(strategy="prior")
    else:
        model = LogisticRegression(C=0.3, max_iter=600, random_state=SEED)
    return Pipeline([("pre", pre), ("model", model)])


def fit_temperature(p, y):
    """One temperature on the logits: the bounded log-loss minimum on [0.5, 3]."""
    logits = logit(np.clip(p, 1e-6, 1 - 1e-6))
    fit = minimize_scalar(
        lambda t: log_loss(y, expit(logits / t), labels=[0, 1]), bounds=(0.5, 3), method="bounded"
    )
    return float(fit.x)


def validation_halves(raw):
    """Masks over `raw` for the selection half and the calibration half of the validation
    series, in order of play, and the number of series in each."""
    series = raw.loc[raw.Split.eq("validation"), ["MatchID", "Sequence"]].drop_duplicates()
    series = series.sort_values(["Sequence", "MatchID"])
    midpoint = len(series) // 2
    select = raw.MatchID.isin(series.MatchID.iloc[:midpoint])
    calibrate = raw.MatchID.isin(series.MatchID.iloc[midpoint:])
    return select, calibrate, midpoint, len(series) - midpoint


def training_rows(raw, scope):
    return raw.Split.eq("train") & raw.Season.isin(SCOPES[scope])


def fit_round(x, y, rows, economy, kind, depth=3):
    """One round estimator on `rows`, shown every round from both teams' side."""
    cat, num = round_columns(economy)
    tx, ty = x.loc[rows], y.loc[rows]
    tx = pd.concat([tx, swap_round(tx)], ignore_index=True)
    ty = pd.concat([ty, 1 - ty], ignore_index=True)
    native = kind == "xgboost" and economy != "base"
    return pipeline(cat, num, kind, depth, native_missing=native).fit(tx, ty)


def fit_round_models(x, raw, y, names=None):
    """{name: RoundModel} for the declared round candidates, or only those in `names`."""
    candidates = round_candidates()
    names = list(candidates) if names is None else list(names)
    with_economy = has_economy(x)
    fitted, models = {}, {}

    def estimator(scope, economy, kind, depth=3):
        key = (scope, economy, kind, depth)
        if key not in fitted:
            print(f"Training round / {kind} depth {depth} / {economy} / {scope}", flush=True)
            rows = training_rows(raw, scope)
            if economy == "economy_routed":
                rows &= with_economy
            fitted[key] = fit_round(x, y, rows, economy, kind, depth)
        return fitted[key]

    for name in names:
        spec = candidates[name]
        kind, depth, scope = spec["kind"], spec.get("depth", 3), spec["scope"]
        primary = estimator(scope, spec["economy"], kind, depth)
        fallback = None
        if spec["economy"] == "economy_routed":
            fallback = estimator(scope, "base", kind, depth)
        models[name] = RoundModel(primary, fallback)
    return models


def fit_player_models(x, raw, y, names=None):
    """{name: Pipeline} for the declared player candidates, or only those in `names`."""
    candidates = player_candidates()
    models = {}
    for name in list(candidates) if names is None else list(names):
        spec = candidates[name]
        print(f"Training player / {name}", flush=True)
        rows = training_rows(raw, spec["scope"])
        kind = spec.get("kind", "logistic")
        model = pipeline(spec["cat"], spec["num"], kind, native_missing=kind == "xgboost")
        models[name] = model.fit(x.loc[rows], y.loc[rows])
    return models


def brief(result):
    return {key: result[key] for key in SCALARS}


def choose(models, x, raw, target, symmetric):
    """Select on the first half of the validation series, calibrate on the second.

    Reads training and validation rows only, whatever `raw` holds.
    """
    select, calibrate, selection_series, calibration_series = validation_halves(raw)
    comparison = {
        name: metrics(target.loc[select], probabilities(model, x.loc[select], symmetric))
        for name, model in models.items()
    }
    eligible = [name for name in models if not name.startswith("diagnostic_")]
    selected = min(eligible, key=lambda name: comparison[name]["log_loss"])
    cy = target.loc[calibrate].to_numpy()
    cp = probabilities(models[selected], x.loc[calibrate], symmetric)
    temperature = fit_temperature(cp, cy)
    report = {
        "selected": selected,
        "temperature": temperature,
        "selection_series": selection_series,
        "calibration_series": calibration_series,
        "validation_selection": comparison,
        "ranking": sorted(eligible, key=lambda name: comparison[name]["log_loss"]),
        "calibration_validation_before": metrics(cy, cp),
        "calibration_validation_after": metrics(
            cy, probabilities(models[selected], x.loc[calibrate], symmetric, temperature)
        ),
    }
    return selected, temperature, report


def develop(frames):
    """Everything that may be decided without the test season.

    `frames` must hold no test row. Returns the features, fitted candidates and choices.
    """
    for name in FRAMES:
        if frames[name].Split.eq("test").any():
            raise ValueError("Development must not be given test rows")
    p, r = frames["players"], frames["rounds"]
    rx = round_inputs(r)
    round_models = fit_round_models(rx, r, r.Team1_RoundWon)
    round_selected, round_temperature, round_report = choose(
        round_models, rx, r, r.Team1_RoundWon, True
    )
    select, _, _, _ = validation_halves(r)
    econ = has_economy(rx)
    for label, rows in (("with_economy", select & econ), ("without_economy", select & ~econ)):
        round_report[f"validation_selection_{label}"] = {
            name: metrics(r.Team1_RoundWon[rows], probabilities(model, rx.loc[rows], True))
            for name, model in round_models.items()
        }
    px = scoreboard_controls(player_features(p))
    player_models = fit_player_models(px, p, p.TeamWon)
    player_selected, player_temperature, player_report = choose(
        player_models, px, p, p.TeamWon, False
    )
    return {
        "round": (round_models, round_selected, round_temperature, round_report),
        "player": (player_models, player_selected, player_temperature, player_report),
    }


def selection_record(state, audit, environment):
    """What was chosen and what it was chosen over, without the bulky calibration curves."""
    record = {
        "schema_version": 1,
        "environment": environment,
        "source_revision": audit["source_revision"],
        "candidates_sha256": candidates_hash(),
        "test_rows_read": 0,
        "protocol": PROTOCOL,
        "splits": audit["splits"],
        "peer_context": "ContextIndex fitted on every training row (2021-2024), whatever "
        "scope the selected player model was trained on",
    }
    for task in ("round", "player"):
        _, selected, temperature, report = state[task]
        entry = {
            "selected": selected,
            "selected_candidate": declared()[task][selected],
            "temperature": temperature,
            "selection_series": report["selection_series"],
            "calibration_series": report["calibration_series"],
            "ranking": report["ranking"],
            "validation_selection": {
                name: brief(result) for name, result in report["validation_selection"].items()
            },
            "calibration_validation_before": brief(report["calibration_validation_before"]),
            "calibration_validation_after": brief(report["calibration_validation_after"]),
        }
        for label in ("with_economy", "without_economy"):
            key = f"validation_selection_{label}"
            if key in report:
                entry[key] = {name: brief(result) for name, result in report[key].items()}
        record[task] = entry
    return record


def same_selection(record, fresh):
    """Reasons the committed record and a fresh selection differ; empty when they agree."""
    problems = []
    for key in ("source_revision", "candidates_sha256"):
        if record.get(key) != fresh[key]:
            problems.append(f"{key} differs")
    for task in ("round", "player"):
        old, new = record.get(task, {}), fresh[task]
        if old.get("selected") != new["selected"]:
            problems.append(f"{task}: selected {new['selected']}, record {old.get('selected')}")
            continue
        if abs(old["temperature"] - new["temperature"]) > SAME:
            problems.append(f"{task}: temperature differs")
        if set(old["validation_selection"]) != set(new["validation_selection"]):
            problems.append(f"{task}: candidates differ")
            continue
        for name, result in new["validation_selection"].items():
            if abs(old["validation_selection"][name]["log_loss"] - result["log_loss"]) > SAME:
                problems.append(f"{task}: validation log loss of {name} differs")
    return problems


def candidates_hash():
    return hashlib.sha256(json.dumps(declared(), sort_keys=True).encode()).hexdigest()


def run_environment(command):
    """Where and from which commit a run was made, for the record."""

    def run(*cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    return {
        "command": command,
        "git_sha": run("git", "rev-parse", "HEAD"),
        "git_dirty": bool(run("git", "status", "--porcelain", "--untracked-files=no")),
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "machine": platform.machine(),
        "cpu": run("sysctl", "-n", "machdep.cpu.brand_string") or platform.processor(),
        "memory_bytes": int(run("sysctl", "-n", "hw.memsize") or 0) or None,
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "packages": {
            name: importlib.metadata.version(name)
            for name in ["numpy", "pandas", "scikit-learn", "xgboost", "shap", "joblib", "scipy"]
        },
    }


def peak_memory_bytes():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes, Linux kilobytes.
    return int(peak if sys.platform == "darwin" else peak * 1024)


def version_of(revision, selection_bytes):
    root = Path(__file__).resolve().parents[1]
    fingerprint = hashlib.sha256(revision.encode())
    for name in TRAINING_CODE:
        fingerprint.update((root / name).read_bytes())
    fingerprint.update((root / "requirements.lock").read_bytes())
    fingerprint.update(selection_bytes)
    return "v1-" + fingerprint.hexdigest()[:12]


def save_plots(report, directory):
    os.environ.setdefault("MPLCONFIGDIR", str(Path(".cache/matplotlib").resolve()))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(10, 4), constrained_layout=True)
    for ax, task in zip(axes, ["round", "player"]):
        curve = report[task]["test_selected"]["calibration"]
        ax.plot([0, 1], [0, 1], "--", color="grey")
        ax.plot(
            [c["predicted"] for c in curve], [c["observed"] for c in curve], "o-", color="#e94b63"
        )
        ax.set(
            title=f"{task.title()} held-out calibration",
            xlabel="Predicted probability",
            ylabel="Observed fraction",
            xlim=(0, 1),
            ylim=(0, 1),
        )
    fig.savefig(directory / "calibration.png", dpi=160)
    plt.close(fig)
    features = report["global_features"][:12][::-1]
    fig, ax = plt.subplots(figsize=(9, 5), constrained_layout=True)
    ax.barh([f["feature"] for f in features], [f["importance"] for f in features], color="#e94b63")
    ax.set(
        xlabel="Mean absolute contribution (log-odds)",
        title="Player model behavior; not causal contribution",
    )
    fig.savefig(directory / "feature-importance.png", dpi=160)
    plt.close(fig)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path, default=Path("data/normalized"))
    parser.add_argument("--output", type=Path, default=Path("ml/artifacts"))
    parser.add_argument(
        "--selection", type=Path, default=SELECTION, help="The selection record to write or obey."
    )
    parser.add_argument(
        "--development",
        action="store_true",
        help="Select and calibrate without reading a test row, write the selection record, stop.",
    )
    args = parser.parse_args(argv)
    np.random.seed(SEED)
    started = time.perf_counter()
    environment = run_environment(shlex.join(["python", "-m", "ml.train", *argv]))
    # Neither step loads a test row here. The second step loads them further down, once.
    frames, build = load_frames(args.data_dir, include_test=False)
    audit = check_frames(frames, build)
    if audit["errors"]:
        raise ValueError(audit["errors"])
    if args.development:
        record = selection_record(develop(frames), audit, environment)
        record["wall_seconds"] = round(time.perf_counter() - started, 1)
        record["peak_memory_bytes"] = peak_memory_bytes()
        args.selection.parent.mkdir(parents=True, exist_ok=True)
        args.selection.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")
        summary = {task: record[task]["selected"] for task in ("round", "player")}
        print(json.dumps({"selection": str(args.selection), **summary}, indent=2))
        return
    if not args.selection.is_file():
        raise SystemExit(
            f"No selection record at {args.selection}. Run python -m ml.train --development "
            "and commit the record before the run that reads the test season."
        )
    selection_bytes = args.selection.read_bytes()
    record = json.loads(selection_bytes)
    version = version_of(build["revision"], selection_bytes)
    destination = args.output / version
    if destination.is_dir():
        load_bundle(destination)
        print(f"Verified existing candidate: {version}")
        return
    state = develop(frames)
    problems = same_selection(record, selection_record(state, audit, environment))
    if problems:
        raise SystemExit(
            "The selection does not match the committed record; the test season was not read. "
            + "; ".join(problems)
        )
    # Frozen. This is the first and only place the test season is loaded.
    del frames
    frames, full_build = load_frames(args.data_dir)
    if full_build["revision"] != build["revision"]:
        raise SystemExit("The build changed while training was running")
    args.output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output) as staging:
        out = Path(staging) / version
        out.mkdir()
        train_candidate(frames, build, state, record, version, out, environment)
        report = json.loads((out / "metrics.json").read_text())
        report["environment"]["wall_seconds"] = round(time.perf_counter() - started, 1)
        report["environment"]["peak_memory_bytes"] = peak_memory_bytes()
        (out / "metrics.json").write_text(json.dumps(report, indent=2, allow_nan=False))
        write_manifest(out, version, build, selection_bytes)
        try:
            out.rename(destination)
        except OSError:
            # A concurrent training process may have published this version first.
            if not destination.is_dir():
                raise
            load_bundle(destination)
    print(f"Candidate ready for import: {version}")


def write_manifest(out, version, build, selection_bytes):
    manifest = {
        "version": version,
        "source_revision": build["revision"],
        "selection_record_sha256": hashlib.sha256(selection_bytes).hexdigest(),
        "packages": {
            name: importlib.metadata.version(name)
            for name in ["numpy", "pandas", "scikit-learn", "xgboost", "shap", "joblib"]
        },
        "sha256": {
            f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in out.iterdir() if f.is_file()
        },
        "trusted_local_artifacts_only": True,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))


def held_out_report(model, temperature, models, x, raw, target, symmetric, columns, extra):
    """The frozen choice on the test season, and every declared candidate uncalibrated."""
    test = raw.Split.eq("test")
    predictions = probabilities(model, x.loc[test], symmetric, temperature)
    y = target.loc[test].to_numpy()
    return {
        "test_predeclared_models_uncalibrated": {
            name: metrics(y, probabilities(m, x.loc[test], symmetric)) for name, m in models.items()
        },
        "test_selected": metrics(y, predictions),
        "test_log_loss_95pct_series_bootstrap": grouped_interval(raw.loc[test], y, predictions),
        "slices": slices(x.loc[test].assign(**extra), y, predictions, columns + list(extra)),
    }


def known_categories(model, columns):
    """{column: values the fitted encoder knows}; empty for a model with no such input."""
    if not columns:
        return {}
    encoder = model.named_steps["pre"].named_transformers_["category"]
    return {c: set(values) for c, values in zip(columns, encoder.categories_)}


def rounded(value):
    """Floats to six decimals, all the way down: a record is read by people, not refitted."""
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    if isinstance(value, list):
        return [rounded(item) for item in value]
    if isinstance(value, float):
        return round(value, 6)
    return value


def round_request(spec, known_maps):
    """What a caller must send for one round prediction. Stage 3 builds the endpoint on this."""
    routed = spec["economy"] == "economy_routed"
    uses_economy = spec["economy"] != "base"
    if not uses_economy:
        absent = "The model has no economy input; economy values are ignored."
        partial = absent
    elif routed:
        absent = (
            "The fallback model predicts the round. It has the same kind and training scope "
            "and no economy input. The answer is a calibrated probability, less sharp than "
            "one made with economy."
        )
        partial = "Treated as absent: the fallback model predicts the round."
    else:
        absent = "The same model predicts the round with every economy input missing."
        partial = "The same model predicts the round with the absent values missing."
    return {
        "endpoint": "POST /api/analysis/round",
        "call": "ml.models.inference.probabilities(bundle['round_model'], frame, True, "
        "bundle['round_temperature']) on a one-row frame with the columns below",
        "output": "P(Team 1 wins the round). Swapping the two teams gives one minus it.",
        "inputs": [
            {
                "column": "Map",
                "type": "string",
                "required": True,
                "known_values": sorted(known_maps),
                "note": "A map the model was not trained on is accepted and contributes "
                "nothing to the prediction.",
            },
            {"column": "RoundNumber", "type": "integer", "required": True, "minimum": 1},
            {"column": "Team1_PreScore", "type": "integer", "required": True, "minimum": 0},
            {"column": "Team2_PreScore", "type": "integer", "required": True, "minimum": 0},
            {
                "column": "ScoreDiff",
                "type": "integer",
                "required": True,
                "derived": "Team1_PreScore - Team2_PreScore",
            },
            {
                "column": "Team1_Side",
                "type": "string",
                "required": True,
                "values": ["attack", "defend"],
                "note": "Overtime sides are known in this dataset: teams swap every round "
                "from round 25, and round 25 is played on the sides of round 1. 'unknown' "
                "is still accepted and contributes nothing.",
            },
            {
                "column": "Phase",
                "type": "string",
                "required": True,
                "derived": "first_half for rounds 1-12, second_half for 13-24, overtime after",
            },
            {
                "column": "PreviousWin",
                "type": "number",
                "required": True,
                "values": [0, 0.5, 1],
                "note": "1 if Team 1 won the previous round of the map, 0 if it lost it, 0.5 "
                "on round 1.",
            },
            *[
                {
                    "column": column,
                    "type": "number",
                    "required": False,
                    "unit": "credits",
                    "minimum": 0,
                    "note": "Buy-phase value: known once both teams have bought, before the "
                    "round is played.",
                }
                for column in ECONOMY_VALUES
            ],
        ],
        "economy": {
            "used_by_the_selected_model": uses_economy,
            "rule": "Send all four economy values or none of them.",
            "when_absent": absent,
            "when_only_some_are_sent": partial,
            "computed_by_the_model": {
                "LoadoutDiff": "Team1_LoadoutValue - Team2_LoadoutValue",
                "RemainingCreditsDiff": "Team1_RemainingCredits - Team2_RemainingCredits",
                "BuyClassDiff": "buy level of Team 1 minus Team 2, where the level is 0 under "
                f"{BUY_CLASS_FLOORS[0]:,} credits of loadout value, 1 from {BUY_CLASS_FLOORS[0]:,}, "
                f"2 from {BUY_CLASS_FLOORS[1]:,} and 3 from {BUY_CLASS_FLOORS[2]:,}",
            },
            "never": "Do not send 0 for a value that is not known. Zero is a real loadout value.",
        },
        "not_inputs": {
            "Patch": "Dropped. The dataset has no patches. A Patch column is ignored.",
            "Season": "Not an input: the model must serve seasons it never saw.",
        },
        "the_endpoint_today": "Sends Map, Patch, RoundNumber, both pre-scores, ScoreDiff, "
        "Team1_Side, Phase and PreviousWin, and no economy. That still returns a prediction, "
        "made as described under when_absent. It also forces Team1_Side to 'unknown' in "
        "overtime, which this model does not need.",
    }


def train_candidate(frames, build, state, record, version, out, environment):
    """Score the test season with the frozen choices in `state` and write the version files.

    `state` comes from `develop` on the rows that are not test rows, after it was checked
    against the committed record. Nothing here selects or calibrates, and neither model is
    fitted again. The peer context is fitted here, on training rows only.
    """
    full_audit = check_frames(frames, build)
    if full_audit["errors"]:
        raise ValueError(full_audit["errors"])
    if full_audit["counts"] != {
        "games": build["rows"]["games"],
        "players": build["rows"]["game_players"],
        "rounds": build["rows"]["rounds"],
    }:
        raise ValueError("Frames do not hold every row of the build")
    round_models, round_selected, rt, rr = state["round"]
    player_models, player_selected, pt, pr = state["player"]
    rm, pm = round_models[round_selected], player_models[player_selected]
    round_spec = round_candidates()[round_selected]
    player_spec = player_candidates()[player_selected]
    p, r = frames["players"], frames["rounds"]
    rx, px = round_inputs(r), scoreboard_controls(player_features(p))

    feature_dir = Path("ml/data") / version
    feature_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=feature_dir) as staging:
        round_file = Path(staging) / "round.parquet"
        player_file = Path(staging) / "player.parquet"
        rx.join(r[["GameID", "MatchID", "Split", "Team1_RoundWon"]]).to_parquet(
            round_file, index=False
        )
        px.to_parquet(player_file, index=False)
        round_file.replace(feature_dir / round_file.name)
        player_file.replace(feature_dir / player_file.name)

    known_maps = full_audit["profiles"]["rounds"]["categories"]["Map"]
    schema = {
        "version": version,
        "source_revision": build["revision"],
        "round_features": rx.dtypes.astype(str).to_dict(),
        "round_selected": {"name": round_selected, **round_spec},
        "round_model_inputs": sum(round_columns(round_spec["economy"]), []),
        "round_request": round_request(round_spec, known_maps),
        "player_selected": {"name": player_selected, **player_spec},
        "player_primary_features": player_spec["cat"] + player_spec["num"],
        "player_feature_sets": {"categorical": PLAYER_CAT, "numeric": PLAYER_NUM},
        "excluded_round": ["WinType_POST_ROUND", "Team1_BuyClass", "Team2_BuyClass"],
        "excluded_player": [
            "KAST_Percent",
            "Econ",
            "PlusMinus",
            "FKFD_PlusMinus",
            "Rating",
            "PlayerID",
            "TeamSide",
        ],
        "seed": SEED,
    }
    (out / "feature-schema.json").write_text(json.dumps(schema, indent=2))

    economy = has_economy(rx)
    round_test = held_out_report(
        rm,
        rt,
        round_models,
        rx,
        r,
        r.Team1_RoundWon,
        True,
        ROUND_CAT,
        {"Economy": np.where(economy[r.Split.eq("test")], "with_economy", "without_economy")},
    )
    rr.update(round_test)
    sample = rx.loc[r.Split.eq("test")].iloc[:1000]
    forward = probabilities(rm, sample, True, rt)
    backward = probabilities(rm, swap_round(sample), True, rt)
    rr["max_swap_error"] = float(np.max(np.abs(forward + backward - 1)))
    round_known = known_categories(rm.primary, ROUND_CAT)
    rr["rows_by_split"] = {
        split: {
            "rounds": int(rows.sum()),
            "predicted_without_economy": int((rows & ~economy).sum()),
            "on_a_map_the_model_never_saw": int((rows & ~rx.Map.isin(round_known["Map"])).sum()),
        }
        for split in full_audit["splits"]
        for rows in [r.Split.eq(split)]
    }

    player_missing = px[player_spec["num"]].isna()
    player_known = known_categories(pm, player_spec["cat"])
    unseen = pd.DataFrame(
        {c: ~px[c].isin(values) for c, values in player_known.items()}, index=px.index
    )
    player_test = held_out_report(
        pm,
        pt,
        player_models,
        px,
        p,
        p.TeamWon,
        False,
        ["Map", "Agent"],
        {
            "Inputs": np.where(
                player_missing[p.Split.eq("test")].any(axis=1), "some_missing", "complete"
            )
        },
    )
    pr.update(player_test)
    pr["excluded_unreliable_outcome_rows"] = 0

    print("Computing training-only peer references and explanations", flush=True)
    context = ContextIndex().fit(px.loc[p.Split.eq("train")])
    contextual = context.transform(px)
    pp = probabilities(pm, px, temperature=pt)
    if player_selected == "prior":
        raise RuntimeError("Selected prior has no feature explanation; inspect data")
    values, base, names, method = explain(pm, px)
    values = fold_imputed(values, names, px[player_spec["num"]])
    missing_inputs = [
        [c for c, absent in zip(player_spec["num"], row) if absent]
        for row in player_missing.to_numpy()
    ]
    unseen_inputs = [[c for c, new in zip(unseen.columns, row) if new] for row in unseen.to_numpy()]
    # A tree model has no indicator columns: the term of an input it did not have is the effect
    # of that absence, and is named as one, under the name a linear model's indicator has.
    absence = {
        f"numeric__{c}": f"numeric__missingindicator_{c}"
        for c in player_spec["num"]
        if f"numeric__missingindicator_{c}" not in names
    }
    with (out / "player-predictions.jsonl").open("w") as handle:
        for i, row in enumerate(p.itertuples()):
            top = np.argsort(np.abs(values[i]))[-8:][::-1]
            renamed = {f"numeric__{c}" for c in missing_inputs[i]} & absence.keys()
            item = {
                "game_id": int(row.GameID),
                "player_id": int(row.PlayerID),
                "model_version": version,
                **contextual[i],
                "association_probability": float(pp[i]),
                # Inputs of the player model this row does not have. Its probability was made
                # without them. In the explanation their effect is under missingindicator_<input>.
                "missing_inputs": missing_inputs[i],
                # Inputs whose value the model was never trained on; they contribute nothing.
                "unseen_categories": unseen_inputs[i],
                "explanation": {
                    "method": method,
                    "base_log_odds": base,
                    "raw_log_odds": float(base + values[i].sum()),
                    "temperature": pt,
                    "top": [
                        {
                            "feature": absence[names[j]] if names[j] in renamed else names[j],
                            "contribution": float(values[i, j]),
                        }
                        for j in top
                    ],
                    "other_contribution": float(values[i].sum() - values[i, top].sum()),
                },
            }
            handle.write(json.dumps(rounded(item), allow_nan=False) + "\n")
    pd.DataFrame(
        {
            "game_id": r.GameID,
            "round_number": r.RoundNumber,
            "probability": probabilities(rm, rx, True, rt),
        }
    ).to_parquet(out / "round-predictions.parquet", index=False)

    partial = np.array([bool(item["missing_components"]) for item in contextual])
    pr["rows_by_split"] = {
        split: {
            "player_rows": int(rows.sum()),
            "with_a_missing_model_input": int((rows & player_missing.any(axis=1)).sum()),
            "missing_by_input": {
                c: int((rows & player_missing[c]).sum()) for c in player_spec["num"]
            },
            "with_an_unseen_category": int((rows & unseen.any(axis=1)).sum())
            if len(unseen.columns)
            else 0,
            "unseen_by_input": {c: int((rows & unseen[c]).sum()) for c in unseen.columns},
            "score_from_fewer_than_six_components": int((rows & partial).sum()),
            "peer_level": {
                level: int(n)
                for level, n in pd.Series([c["peer_level"] for c in contextual])[rows.to_numpy()]
                .value_counts()
                .items()
            },
        }
        for split in full_audit["splits"]
        for rows in [p.Split.eq(split)]
    }

    test_rows = p.Split.eq("test").to_numpy()
    test_values = values[test_rows]
    global_features = sorted(
        [
            {"feature": name, "importance": float(np.abs(test_values[:, i]).mean())}
            for i, name in enumerate(names)
        ],
        key=lambda item: -item["importance"],
    )
    # Always provide actual TreeSHAP research output, even when logistic wins selection.
    shap_sample = px.loc[p.Split.eq("test")].iloc[:2000]
    sv, _, sn, _ = explain(player_models[f"xgboost__{player_spec['scope']}"], shap_sample)
    tree_global = sorted(
        [{"feature": n, "importance": float(np.abs(sv[:, i]).mean())} for i, n in enumerate(sn)],
        key=lambda item: -item["importance"],
    )
    z, _, _ = context.standardize(px.loc[p.Split.eq("test")])
    full_score = np.nanmean(z, axis=1)
    score_sensitivity = {
        c: float(np.corrcoef(full_score, np.nanmean(np.delete(z, i, axis=1), axis=1))[0, 1])
        for i, c in enumerate(COMPONENTS)
    }
    report = {
        "version": version,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "environment": environment,
        "source_revision": build["revision"],
        "selection_record": {
            "environment": record["environment"],
            "matches_this_run": True,
        },
        "splits": full_audit["splits"],
        "round": rr,
        "player": pr,
        "global_features": global_features,
        "global_explanation_method": method,
        "xgboost_shap": tree_global,
        "xgboost_shap_sample_n": len(shap_sample),
        "heuristic_leave_one_component_out_correlation": score_sensitivity,
        "limitations": full_audit["warnings"]
        + [
            "Player models observe the finished scoreboard; predictions are retrospective associations",
            "Heuristic index weights are equal, not learned causal contributions",
            "Clutch and objective counts lack opportunity denominators",
            "A score made from fewer than six components is ranked among scores made from all six",
            "Confidence intervals resample series; limited to the 2026 test season",
            "Training and validation rows have in-sample or fitting-period predictions; test rows are held out",
            "Map slices measure performance within maps the model saw, not transfer to a new map",
        ],
        "protocol": PROTOCOL,
    }
    (out / "metrics.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    (out / "audit.json").write_text(json.dumps(full_audit, indent=2, allow_nan=False))
    bundle = {
        "version": version,
        "round_model": rm,
        "round_temperature": rt,
        "player_model": pm,
        "player_temperature": pt,
        "context": context,
        "schema": schema,
    }
    joblib.dump(bundle, out / "bundle.joblib", compress=3)
    save_plots(report, out)
    print(
        json.dumps(
            {
                "version": version,
                "round": brief(rr["test_selected"]),
                "player": brief(pr["test_selected"]),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
