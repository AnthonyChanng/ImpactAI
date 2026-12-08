"""Research ranges stay optional, verified, and tied to matching observations."""

import hashlib
import json
from copy import deepcopy

import pandas as pd
import pytest

from backend.app.schemas import PeerRangesOut
from backend.app.services.peer_ranges import PeerRanges
from ml.features.build import COMPONENTS

REVISION = "a" * 64


def write_sample(
    root, *, duplicate=False, nominal=0.8, reversed_range=False, revision=REVISION, extra=None
):
    """A saved research run for the build `revision`, and the performance its one row is for.
    `revision=None` writes a run that names no build, as runs on the old dataset do."""
    row = {
        "GameID": 1,
        "PlayerID": 2,
        "MatchID": 3,
        "Map": "Ascent",
        "Agent": "jett",
        "NumRounds": 20,
        **(extra or {}),
    }
    for component in COMPONENTS:
        row[f"{component}_observed"] = 0.2
        for q, value in zip(
            (0.1, 0.5, 0.9), (0.4, 0.2, 0.1) if reversed_range else (0.1, 0.2, 0.4)
        ):
            row[f"candidate_calibrated_{component}_q{q}"] = value
    pd.DataFrame([row, row] if duplicate else [row]).to_parquet(
        root / "diagnostic-predictions.parquet"
    )
    (root / "results.json").write_text(
        json.dumps(
            {
                **({} if revision is None else {"source_revision": revision}),
                "nominal_coverage": nominal,
                "confirmation": {
                    "candidate_calibrated": {
                        "by_component": {c: {"coverage": 0.77} for c in COMPONENTS}
                    }
                },
            }
        )
    )
    (root / "checksums.json").write_text(
        json.dumps(
            {
                name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                for name in ("results.json", "diagnostic-predictions.parquet")
            }
        )
    )
    return {
        "player_id": 2,
        "agent": "jett",
        "game": {
            "id": 1,
            "match_id": 3,
            "map": "Ascent",
            "num_rounds": 20,
            "split": "validation",
        },
        "impact": {"components": {c: {"value": 0.2} for c in COMPONENTS}},
    }


def test_verified_ranges_expose_measured_coverage_and_reject_source_mismatch(tmp_path):
    performance = write_sample(tmp_path)
    ranges = PeerRanges(tmp_path, REVISION)
    result = PeerRangesOut.model_validate(ranges.for_performance(performance))
    assert result.available
    assert result.components["Combat"].measured_coverage == 0.77
    assert result.components["Combat"].low == 0.1
    for change in ("value", "map", "split", "missing"):
        changed = deepcopy(performance)
        if change == "value":
            changed["impact"]["components"]["Combat"]["value"] = 10
        elif change == "missing":
            # A map without clutch statistics has no Clutches component to compare.
            del changed["impact"]["components"]["Clutches"]
        else:
            changed["game"][change] = {"map": "Breeze", "split": "test"}[change]
        answer = PeerRangesOut.model_validate(ranges.for_performance(changed))
        assert not answer.available and "does not match" in answer.reason
    performance["game"]["id"] = 99
    assert "outside" in ranges.for_performance(performance)["reason"]


@pytest.mark.parametrize(
    "saved,active",
    [(REVISION, "b" * 64), (REVISION, None), (None, REVISION), (None, None)],
)
def test_a_run_of_another_dataset_build_is_never_looked_up(tmp_path, saved, active):
    """Game and player IDs of the old dataset can collide with this build's. Its run has
    dates and patches and names no build; it must answer unavailable, not raise or match."""
    performance = write_sample(
        tmp_path, revision=saved, extra={"Date": "2021-10-01", "Patch": "3.0"}
    )
    ranges = PeerRanges(tmp_path, active)
    assert ranges.rows == {}
    answer = PeerRangesOut.model_validate(ranges.for_performance(performance))
    assert not answer.available and answer.components == {}
    assert "no research sample exists for the dataset build" in answer.reason


def test_checksum_rejection_and_missing_optional_files(tmp_path):
    performance = write_sample(tmp_path)
    with (tmp_path / "results.json").open("a") as f:
        f.write(" ")
    result = PeerRanges(tmp_path, REVISION).for_performance(performance)
    assert not result["available"] and "failed verification" in result["reason"]
    missing = PeerRanges(tmp_path / "missing", REVISION).for_performance(performance)
    assert not missing["available"] and "no saved research sample" in missing["reason"]


@pytest.mark.parametrize(
    "options", [{"duplicate": True}, {"nominal": 1.5}, {"reversed_range": True}]
)
def test_malformed_saved_ranges_fail_closed_with_valid_unavailable_response(tmp_path, options):
    performance = write_sample(tmp_path, **options)
    result = PeerRangesOut.model_validate(
        PeerRanges(tmp_path, REVISION).for_performance(performance)
    )
    assert not result.available


@pytest.mark.parametrize(
    "column,value",
    [
        ("MatchID", None),
        ("GameID", 1.5),
        ("NumRounds", 0),
        ("Combat_observed", float("nan")),
        ("Combat_observed", "invalid"),
        ("Map", None),
    ],
)
def test_malformed_research_context_is_rejected_before_serving(tmp_path, column, value):
    performance = write_sample(tmp_path)
    path = tmp_path / "diagnostic-predictions.parquet"
    frame = pd.read_parquet(path)
    frame[column] = value
    frame.to_parquet(path)
    checksums = tmp_path / "checksums.json"
    hashes = json.loads(checksums.read_text())
    hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    checksums.write_text(json.dumps(hashes))
    result = PeerRangesOut.model_validate(
        PeerRanges(tmp_path, REVISION).for_performance(performance)
    )
    assert not result.available
    assert "failed verification" in result.reason
