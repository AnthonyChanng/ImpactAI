"""Read verified, saved research comparisons without loading executable model bundles."""

import hashlib
import json
import logging
import math
from numbers import Real
from pathlib import Path

import pandas as pd

from ml.features.build import COMPONENTS

logger = logging.getLogger(__name__)


def verify(directory, hashes, name):
    if hashlib.sha256((directory / name).read_bytes()).hexdigest() != hashes[name]:
        raise ValueError("Research checksum mismatch")


class PeerRanges:
    """Saved research ranges for one dataset build.

    `source_revision` is the build the active model was trained on. A saved run is read only
    if its results.json names the same build: game and player IDs of another dataset can
    collide with this one's, so its rows must never be looked up. Without a matching run every
    answer is "unavailable" with the reason.
    """

    def __init__(self, directory: Path, source_revision: str | None = None):
        self.rows = {}
        self.coverage = {}
        self.run = directory.name
        self.nominal = 0.8
        self.reason = "Experimental ranges are unavailable; no saved research sample is configured."
        if not directory.exists():
            return
        try:
            hashes = json.loads((directory / "checksums.json").read_text())
            verify(directory, hashes, "results.json")
            result = json.loads((directory / "results.json").read_text())
            if source_revision is None or result.get("source_revision") != source_revision:
                self.reason = (
                    "Experimental ranges are unavailable; no research sample exists for the "
                    "dataset build this model was trained on."
                )
                return
            verify(directory, hashes, "diagnostic-predictions.parquet")
            self.nominal = float(result["nominal_coverage"])
            if not 0 < self.nominal < 1:
                raise ValueError("Invalid nominal coverage")
            self.coverage = {
                c: float(
                    result["confirmation"]["candidate_calibrated"]["by_component"][c]["coverage"]
                )
                for c in COMPONENTS
            }
            if any(not 0 <= value <= 1 for value in self.coverage.values()):
                raise ValueError("Invalid measured coverage")
            frame = pd.read_parquet(directory / "diagnostic-predictions.parquet")
            required = {
                "GameID",
                "PlayerID",
                "MatchID",
                "Map",
                "Agent",
                "NumRounds",
            }
            required.update(f"{c}_observed" for c in COMPONENTS)
            required.update(
                f"candidate_calibrated_{c}_q{q}" for c in COMPONENTS for q in (0.1, 0.5, 0.9)
            )
            if not required.issubset(frame.columns):
                raise ValueError("Research observation columns are missing")
            if frame.duplicated(["GameID", "PlayerID"]).any():
                raise ValueError("Duplicate research observation")
            for row in frame.to_dict("records"):
                for key in ("GameID", "PlayerID", "MatchID", "NumRounds"):
                    value = row[key]
                    if (
                        isinstance(value, bool)
                        or not isinstance(value, Real)
                        or not math.isfinite(value)
                        or value <= 0
                        or int(value) != value
                    ):
                        raise ValueError("Invalid research observation identifier or round count")
                if any(not isinstance(row[key], str) or not row[key] for key in ("Map", "Agent")):
                    raise ValueError("Invalid research observation context")
                for component in COMPONENTS:
                    if not math.isfinite(row[f"{component}_observed"]):
                        raise ValueError("Invalid observed component")
                    values = [
                        row[f"candidate_calibrated_{component}_q{q}"] for q in (0.1, 0.5, 0.9)
                    ]
                    if not all(math.isfinite(v) for v in values) or values != sorted(values):
                        raise ValueError("Invalid saved interval")
                self.rows[(int(row["GameID"]), int(row["PlayerID"]))] = row
            self.reason = "This performance is outside the saved research sample; experimental ranges are unavailable."
        except (OSError, ValueError, KeyError, TypeError):
            self.rows = {}
            self.nominal = 0.8
            self.coverage = {}
            self.reason = "Experimental ranges are unavailable because the saved research files failed verification."
            logger.warning("Peer-range research files failed verification", exc_info=True)

    def for_performance(self, performance):
        response = {
            "available": False,
            "reason": self.reason,
            "research_run": self.run,
            "nominal_coverage": self.nominal,
            "components": {},
            "limitation": "Experimental ranges of individual observations, evaluated on reused development validation. Coverage is not guaranteed; these are not confidence intervals or causal impact estimates.",
        }
        game = performance["game"]
        row = self.rows.get((game["id"], performance["player_id"]))
        if row is None:
            return response
        # Do not silently join research from a different feature definition. A performance
        # that lacks a component cannot match a research row, which has all six.
        components = performance["impact"]["components"]
        if (
            row["MatchID"] != game["match_id"]
            or row["Map"] != game["map"]
            or row["Agent"] != performance["agent"]
            or row["NumRounds"] != game["num_rounds"]
            or game["split"] != "validation"
            or any(
                c not in components
                or not math.isclose(
                    row[f"{c}_observed"], components[c]["value"], rel_tol=1e-7, abs_tol=1e-9
                )
                for c in COMPONENTS
            )
        ):
            return {
                **response,
                "reason": "The saved research observation does not match this performance.",
            }
        return {
            **response,
            "available": True,
            "reason": None,
            "components": {
                c: {
                    "low": float(row[f"candidate_calibrated_{c}_q0.1"]),
                    "median": float(row[f"candidate_calibrated_{c}_q0.5"]),
                    "high": float(row[f"candidate_calibrated_{c}_q0.9"]),
                    "measured_coverage": self.coverage[c],
                }
                for c in COMPONENTS
            },
        }
