"""Check a prospective holdout against inspected archives using game IDs, series IDs, and dates."""

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd


def read_game_index(path):
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        source.seek(0)
        games = pd.read_csv(
            source,
            usecols=["GameID", "MatchID", "Date"],
            dtype={"GameID": "Int64", "MatchID": "Int64"},
        )
    games["Date"] = pd.to_datetime(games["Date"], utc=True, format="mixed")
    if games.empty or games.isna().any().any():
        raise ValueError(f"{path}: empty index or missing game, series, or date")
    if games.GameID.duplicated().any() or games.groupby("MatchID").Date.nunique().max() > 1:
        raise ValueError(f"{path}: duplicate game or inconsistent series date")
    return games, {
        "path": str(path),
        "sha256": digest,
        "games": len(games),
        "series": int(games.MatchID.nunique()),
        "first": games.Date.min().isoformat(),
        "last": games.Date.max().isoformat(),
    }


def check_holdout(candidate, history, min_series=None):
    games, summary = read_game_index(candidate)
    if not history:
        raise ValueError("Supply a previously inspected archive")
    if min_series is not None and (min_series < 1 or summary["series"] < min_series):
        raise ValueError("Holdout does not meet the requested series count")
    references = []
    for path in history:
        past, reference = read_game_index(path)
        if games.GameID.isin(past.GameID).any() or games.MatchID.isin(past.MatchID).any():
            raise ValueError(f"Holdout overlaps game or series IDs in {path}")
        if games.Date.min() <= past.Date.max():
            raise ValueError(f"Holdout must begin strictly after the last series in {path}")
        references.append(reference)
    return {"holdout": summary, "history": references, "minimum_series": min_series}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="Incoming games index or games_joined.csv")
    parser.add_argument(
        "--history",
        type=Path,
        nargs="+",
        required=True,
        help="Game indices for all previously inspected data",
    )
    parser.add_argument("--min-series", type=int, help="Minimum series count fixed in the protocol")
    args = parser.parse_args()
    print(json.dumps(check_holdout(args.candidate, args.history, args.min_series), indent=2))


if __name__ == "__main__":
    main()
