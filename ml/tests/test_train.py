"""The training flow on the artificial dataset: what is chosen when, and what a record admits."""

import ast
import copy
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml import train
from ml.candidates import declared, player_candidates, round_candidates
from ml.features.build import (
    COMPONENTS,
    ECONOMY_VALUES,
    ROUND_CAT,
    ROUND_ECONOMY,
    ROUND_NUM,
    component_values,
    has_economy,
    player_features,
    round_inputs,
    scoreboard_controls,
    swap_round,
)
from ml.models.inference import load_bundle, probabilities
from ml.models.round import RoundModel
from ml.preprocessing.dataset import FRAMES, load_frames
from ml.tests.trained_version import build_and_select

SPLITS = ("train", "validation", "test")
# What differs between two runs that chose the same things.
RUN_ONLY = {"environment", "source_revision", "wall_seconds", "peak_memory_bytes"}


@pytest.fixture(scope="module")
def players(trained):
    """Player rows of the build, their features, and their records by row position."""
    frames, _ = load_frames(trained.normalized)
    p = frames["players"]
    assert [(r["game_id"], r["player_id"]) for r in trained.records] == list(
        zip(p.GameID, p.PlayerID)
    )
    return p, scoreboard_controls(player_features(p))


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


def test_missing_economy_reaches_xgboost_as_nan(rounds):
    x, y = round_inputs(rounds), rounds.Team1_RoundWon
    model = train.pipeline(ROUND_CAT, ROUND_NUM + ROUND_ECONOMY, "xgboost", native_missing=True)
    model.fit(x, y)
    names = model.named_steps["pre"].get_feature_names_out().tolist()
    seen = pd.DataFrame(model.named_steps["pre"].transform(x), columns=names)
    economy = [f"numeric__{column}" for column in ROUND_ECONOMY]
    assert seen.loc[4:, economy].isna().all().all()
    assert seen.loc[:3, economy].notna().all().all()
    assert not any("missingindicator" in name for name in names)
    assert np.isfinite(model.predict_proba(x)).all()
    # A linear model cannot take NaN: it gets the median and a column that says so.
    linear = train.pipeline(ROUND_CAT, ROUND_NUM + ROUND_ECONOMY, "logistic").fit(x, y)
    linear_names = linear.named_steps["pre"].get_feature_names_out().tolist()
    assert "numeric__missingindicator_LoadoutDiff" in linear_names
    with pytest.raises(ValueError, match="Only XGBoost"):
        train.pipeline(ROUND_CAT, ROUND_NUM, "logistic", native_missing=True)


def test_a_fitted_round_model_is_swap_symmetric_with_and_without_economy(rounds):
    x, y = round_inputs(rounds), rounds.Team1_RoundWon
    primary = train.pipeline(ROUND_CAT, ROUND_NUM + ROUND_ECONOMY, "logistic").fit(x[:4], y[:4])
    fallback = train.pipeline(ROUND_CAT, ROUND_NUM, "logistic").fit(x, y)
    model = RoundModel(primary, fallback)
    p = probabilities(model, x, True, 0.9)
    np.testing.assert_allclose(p + probabilities(model, swap_round(x), True, 0.9), 1)
    assert ((p > 0) & (p < 1)).all()


def test_the_candidates_are_declared_before_anything_is_trained(trained):
    record = json.loads(trained.selection.read_text())
    assert record["candidates_sha256"] == train.candidates_hash()
    for task in ("round", "player"):
        names = set(declared()[task])
        assert set(record[task]["validation_selection"]) == names
        assert record[task]["selected"] == record[task]["ranking"][0]
        assert not [name for name in record[task]["ranking"] if name.startswith("diagnostic_")]
        assert record[task]["selected_candidate"] == declared()[task][record[task]["selected"]]
    # Every way of handling economy, at both scopes, for each kind of model, and the prior.
    assert set(round_candidates()) == {"prior"} | {
        f"{kind}__{economy}__{scope}"
        for kind in ("logistic", "xgboost_depth3", "xgboost_depth5")
        for economy in ("base", "economy_nan", "economy_routed")
        for scope in ("2021-2024", "2023-2024")
    }
    assert len(player_candidates()) == 21


def test_validation_halves_follow_the_order_of_play():
    raw = pd.DataFrame(
        {
            "MatchID": [9, 9, 3, 7, 5, 1],
            "Sequence": [1, 1, 2, 3, 4, 5],
            "Split": ["validation"] * 5 + ["test"],
        }
    )
    select, calibrate, selection_series, calibration_series = train.validation_halves(raw)
    assert raw.MatchID[select].tolist() == [9, 9, 3]
    assert raw.MatchID[calibrate].tolist() == [7, 5]
    assert (selection_series, calibration_series) == (2, 2)


def test_development_refuses_test_rows(trained):
    frames, _ = load_frames(trained.normalized)
    with pytest.raises(ValueError, match="must not be given test rows"):
        train.develop(frames)


def test_the_development_step_writes_no_model_version(trained):
    assert not trained.existed_after_development
    record = json.loads(trained.selection.read_text())
    assert record["test_rows_read"] == 0
    assert set(record["splits"]) == {"train", "validation"}
    assert "--development" in record["environment"]["command"]


def test_development_is_the_same_whatever_the_test_season_holds(trained, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    normalized, selection, report = build_and_select(tmp_path, test_season_differs=True)
    # Another 2026: another build, other winners and scoreboards in the test season only.
    assert report["revision"] != trained.build["revision"]
    ours, _ = load_frames(trained.normalized)
    theirs, _ = load_frames(normalized)
    for name in FRAMES:
        before = ours[name].Split.ne("test")
        pd.testing.assert_frame_equal(
            ours[name][before], theirs[name][theirs[name].Split != "test"]
        )
    test = ours["rounds"].Split.eq("test")
    assert not ours["rounds"].Team1_RoundWon[test].equals(theirs["rounds"].Team1_RoundWon[test])
    first, second = json.loads(trained.selection.read_text()), json.loads(selection.read_text())
    assert {k: v for k, v in first.items() if k not in RUN_ONLY} == {
        k: v for k, v in second.items() if k not in RUN_ONLY
    }


def spy_on_loads(monkeypatch):
    loads, original = [], train.load_frames

    def load(directory, include_test=True):
        loads.append(include_test)
        return original(directory, include_test=include_test)

    monkeypatch.setattr(train, "load_frames", load)
    return loads


@pytest.mark.parametrize(
    "change, reason",
    [
        (lambda r: r["round"].update(selected="prior"), "round: selected"),
        (lambda r: r["player"].update(temperature=1.0), "player: temperature differs"),
        (lambda r: r.update(candidates_sha256="0" * 64), "candidates_sha256 differs"),
        (lambda r: r.update(source_revision="0" * 64), "source_revision differs"),
        (
            lambda r: r["round"]["validation_selection"]["prior"].update(log_loss=0.5),
            "round: validation log loss of prior differs",
        ),
    ],
)
def test_the_final_run_obeys_the_record_and_reads_no_test_row_otherwise(
    trained, tmp_path, monkeypatch, change, reason
):
    monkeypatch.chdir(tmp_path)
    record = json.loads(trained.selection.read_text())
    change(record)
    selection, artifacts = tmp_path / "selection.json", tmp_path / "artifacts"
    selection.write_text(json.dumps(record))
    loads = spy_on_loads(monkeypatch)
    with pytest.raises(SystemExit, match="the test season was not read") as refusal:
        train.main(
            ["--data-dir", str(trained.normalized), "--selection", str(selection)]
            + ["--output", str(artifacts)]
        )
    assert reason in str(refusal.value)
    assert loads == [False]
    assert not artifacts.exists() and not (tmp_path / "ml").exists()


def test_the_test_season_is_loaded_once_after_the_record_is_checked(trained, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    record = json.loads(trained.selection.read_text())
    record["note"] = "The same choices, recorded again"
    selection, artifacts = tmp_path / "selection.json", tmp_path / "artifacts"
    selection.write_text(json.dumps(record))
    order = spy_on_loads(monkeypatch)
    compare = train.same_selection

    def checked(*args):
        order.append("record checked")
        return compare(*args)

    monkeypatch.setattr(train, "same_selection", checked)
    train.main(
        ["--data-dir", str(trained.normalized), "--selection", str(selection)]
        + ["--output", str(artifacts)]
    )
    assert order == [False, "record checked", True]
    (directory,) = artifacts.glob("v1-*")
    # Another record is another version, with the same frozen choices and the same numbers.
    assert directory.name != trained.version
    metrics = json.loads((directory / "metrics.json").read_text())
    for task in ("round", "player"):
        assert metrics[task]["selected"] == trained.metrics[task]["selected"]
        assert metrics[task]["test_selected"] == trained.metrics[task]["test_selected"]
    # Asked again, it verifies what is there and trains nothing.
    order.clear()
    train.main(
        ["--data-dir", str(trained.normalized), "--selection", str(selection)]
        + ["--output", str(artifacts)]
    )
    assert order == [False]


def test_same_selection_accepts_only_rounding_noise(trained):
    record = json.loads(trained.selection.read_text())
    fresh = copy.deepcopy(record)
    fresh["round"]["temperature"] += 1e-9
    assert train.same_selection(record, fresh) == []
    fresh["player"]["validation_selection"]["prior"]["log_loss"] += 1e-4
    assert train.same_selection(record, fresh) == ["player: validation log loss of prior differs"]
    del fresh["round"]["validation_selection"]["prior"]
    assert "round: candidates differ" in train.same_selection(record, fresh)


def test_the_version_names_the_data_the_code_and_the_record(trained):
    version = train.version_of("revision", b"{}")
    assert version.startswith("v1-") and len(version) == 15
    assert version == train.version_of("revision", b"{}")
    assert (
        len({version, train.version_of("other", b"{}"), train.version_of("revision", b"{ }")}) == 3
    )
    assert trained.version == train.version_of(
        trained.build["revision"], trained.selection.read_bytes()
    )
    assert trained.manifest["source_revision"] == trained.build["revision"]
    assert set(trained.manifest["sha256"]) >= {
        "bundle.joblib",
        "metrics.json",
        "audit.json",
        "feature-schema.json",
        "player-predictions.jsonl",
        "round-predictions.parquet",
    }
    assert trained.metrics["selection_record"]["matches_this_run"] is True


def test_the_version_covers_every_module_training_imports():
    root = Path(train.__file__).resolve().parents[1]
    # The code that makes the build is stood for by the revision of what it made, so the walk
    # stops there.
    build_code = "ml/preprocessing/vct_build.py"
    seen, queue = set(), ["ml/train.py"]
    while queue:
        name = queue.pop()
        if name in seen or name == build_code:
            continue
        seen.add(name)
        for node in ast.walk(ast.parse((root / name).read_text())):
            modules = []
            if isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            for module in modules:
                path = module.replace(".", "/") + ".py"
                if module.startswith("ml") and (root / path).is_file():
                    queue.append(path)
    assert seen == set(train.TRAINING_CODE)


def test_every_round_gets_a_prediction_with_or_without_economy(trained):
    frames, _ = load_frames(trained.normalized)
    r = frames["rounds"]
    predictions = pd.read_parquet(trained.directory / "round-predictions.parquet")
    assert len(predictions) == len(r) == trained.build["rows"]["rounds"]
    assert predictions.probability.between(0, 1, inclusive="neither").all()
    assert not predictions.duplicated(["game_id", "round_number"]).any()
    x = round_inputs(r)
    economy = has_economy(x)
    counts = trained.metrics["round"]["rows_by_split"]
    for split in SPLITS:
        rows = r.Split.eq(split)
        assert counts[split]["rounds"] == rows.sum()
        assert counts[split]["predicted_without_economy"] == (rows & ~economy).sum() > 0
    assert trained.metrics["round"]["max_swap_error"] < 1e-9
    # A round on a map the model never saw is predicted as on no map in particular.
    bundle, _ = load_bundle(trained.directory)
    corrode = x[x.Map.eq("Corrode")]
    assert counts["test"]["on_a_map_the_model_never_saw"] == len(corrode) > 0
    assert counts["train"]["on_a_map_the_model_never_saw"] == 0
    np.testing.assert_array_equal(
        probabilities(bundle["round_model"], corrode, True),
        probabilities(bundle["round_model"], corrode.assign(Map="Nowhere"), True),
    )


def test_an_agent_the_model_never_saw_contributes_nothing_and_is_counted(trained, players):
    p, x = players
    bundle, _ = load_bundle(trained.directory)
    model, temperature = bundle["player_model"], bundle["player_temperature"]
    spec = trained.schema["player_selected"]
    known = train.known_categories(model, spec["cat"])
    assert "waylay" not in known["Agent"] and "Corrode" not in known["Map"]
    (position,) = np.flatnonzero(x.Agent.eq("waylay"))
    row = x.iloc[[position]]
    assert p.Split.iloc[position] == "test"
    pre = model.named_steps["pre"]
    seen = pd.Series(pre.transform(row)[0], index=pre.get_feature_names_out())
    agent_columns = [name for name in seen.index if name.startswith("category__Agent_")]
    assert len(agent_columns) == len(known["Agent"]) and (seen[agent_columns] == 0).all()
    # Any other name the model never saw gets the same answer: nothing is guessed from it.
    np.testing.assert_array_equal(
        probabilities(model, row), probabilities(model, row.assign(Agent="another new agent"))
    )
    record = trained.records[position]
    assert record["unseen_categories"] == ["Agent"]
    assert record["peer_level"] == "global" and record["exact_context_count"] == 0
    assert record["association_probability"] == pytest.approx(
        probabilities(model, row, temperature=temperature)[0], abs=1e-6
    )
    counts = trained.metrics["player"]["rows_by_split"]
    for split in SPLITS:
        records = [r for r, s in zip(trained.records, p.Split) if s == split]
        assert counts[split]["with_an_unseen_category"] == sum(
            bool(r["unseen_categories"]) for r in records
        )
        for column in spec["cat"]:
            assert counts[split]["unseen_by_input"][column] == sum(
                column in r["unseen_categories"] for r in records
            )
    assert counts["train"]["with_an_unseen_category"] == 0
    assert counts["test"]["unseen_by_input"] == {"Agent": 1, "Map": 10, "LengthBand": 0}


def test_a_prediction_made_with_missing_inputs_says_so(trained, players):
    p, x = players
    spec = trained.schema["player_selected"]
    absent = x[spec["num"]].isna()
    components = component_values(x)
    assert absent.any(axis=1).sum() > 0
    for position, record in enumerate(trained.records):
        assert record["missing_inputs"] == [c for c in spec["num"] if absent[c].iloc[position]]
        present = [c for c in COMPONENTS if pd.notna(components[c].iloc[position])]
        # A component without a value is left out and named. Nothing stands in for it.
        assert list(record["components"]) == present
        assert record["missing_components"] == [c for c in COMPONENTS if c not in present]
        for name in present:
            assert record["components"][name]["value"] == pytest.approx(
                components[name].iloc[position], abs=1e-6
            )
        z = [record["components"][name]["z"] for name in present]
        assert record["score"] == pytest.approx(50 + 15 * np.mean(z), abs=1e-4)
        assert 0 < record["association_probability"] < 1
        # The explanation gives a missing input's effect to its absence, not to a value.
        for term in record["explanation"]["top"]:
            if term["feature"].removeprefix("numeric__") in record["missing_inputs"]:
                assert term["contribution"] == 0
    without_damage = [r for r in trained.records if "ADR" in r["missing_inputs"]]
    assert without_damage and all("Damage" not in r["components"] for r in without_damage)
    counts = trained.metrics["player"]["rows_by_split"]
    for split in SPLITS:
        records = [r for r, s in zip(trained.records, p.Split) if s == split]
        assert counts[split]["player_rows"] == len(records)
        assert counts[split]["with_a_missing_model_input"] == sum(
            bool(r["missing_inputs"]) for r in records
        )
        assert counts[split]["score_from_fewer_than_six_components"] == sum(
            bool(r["missing_components"]) for r in records
        )
        for column in spec["num"]:
            assert counts[split]["missing_by_input"][column] == sum(
                column in r["missing_inputs"] for r in records
            )
        assert sum(counts[split]["peer_level"].values()) == len(records)
    assert counts["test"]["with_a_missing_model_input"] > 0


def test_records_are_rounded_to_six_decimals():
    assert train.rounded({"a": [0.123456789, {"b": 1.0000004}], "c": 3, "d": "0.123456789"}) == {
        "a": [0.123457, {"b": 1.0}],
        "c": 3,
        "d": "0.123456789",
    }


def test_the_round_request_contract_is_stored_with_the_model_and_is_true(trained):
    request = trained.schema["round_request"]
    bundle, _ = load_bundle(trained.directory)
    assert bundle["schema"]["round_request"] == request
    inputs = {item["column"]: item for item in request["inputs"]}
    assert set(inputs) == set(ROUND_CAT + ROUND_NUM + ECONOMY_VALUES)
    assert [c for c, item in inputs.items() if not item["required"]] == ECONOMY_VALUES
    assert set(request["not_inputs"]) == {"Patch", "Season"}
    assert trained.schema["round_selected"]["economy"] == "economy_routed"
    assert request["economy"]["used_by_the_selected_model"] is True
    assert "fallback model" in request["economy"]["when_absent"]
    model, temperature = bundle["round_model"], bundle["round_temperature"]

    def predict(**economy):
        frame = pd.DataFrame(
            [
                {
                    "Map": "Ascent",
                    "RoundNumber": 5,
                    "Team1_PreScore": 3,
                    "Team2_PreScore": 1,
                    "ScoreDiff": 2,
                    "Team1_Side": "attack",
                    "Phase": "first_half",
                    "PreviousWin": 1.0,
                    **economy,
                }
            ]
        )
        return probabilities(model, frame, True, temperature)[0]

    absent = predict()
    assert 0 < absent < 1
    # What the endpoint sends today: a Patch column and no economy.
    assert predict(Patch="unknown") == absent
    # Some of the four values is none of them.
    assert predict(Team1_LoadoutValue=21000, Team2_LoadoutValue=4000) == absent
    values = dict(zip(ECONOMY_VALUES, (21000, 4000, 500, 100)))
    assert predict(**values) > absent
    # The model computes the differences itself; a caller cannot contradict the values.
    assert predict(**values, LoadoutDiff=-17000, BuyClassDiff=-3) == predict(**values)


@pytest.mark.parametrize(
    "economy, uses, absent",
    [
        ("base", False, "no economy input"),
        ("economy_nan", True, "same model"),
        ("economy_routed", True, "fallback model"),
    ],
)
def test_the_round_request_says_what_absent_economy_means(economy, uses, absent):
    request = train.round_request({"economy": economy}, {"Bind", "Ascent"})
    assert request["economy"]["used_by_the_selected_model"] is uses
    assert absent in request["economy"]["when_absent"]
    assert request["inputs"][0]["known_values"] == ["Ascent", "Bind"]
    json.dumps(request)
