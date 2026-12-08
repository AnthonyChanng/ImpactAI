"""Where the first-listed team wins more often than the second.

Usage:
    python -I -m scripts.first_listed_team data/normalized

Team 1 is the team the source lists first. The round model never sees listing order: it is
trained on every round from both teams' side and averages the two at prediction time. So this
describes the data, not a model input. It prints Team 1's share of maps and rounds by season,
by whether a stage or tournament is called a qualifier, and by the commonest round names, and
changes nothing.
"""

import argparse
import json
from pathlib import Path

from ml.preprocessing.vct_build import load

ERAS = {"2021-2022": (2021, 2022), "2023-2026": (2023, 2024, 2025, 2026)}


def labelled(tables):
    """Maps and rounds with their season, stage, tournament and round name."""
    series = (
        tables["matches"][["MatchID", "Season", "StageID", "TournamentID", "MatchType"]]
        .merge(tables["stages"][["StageID", "Stage"]], on="StageID", validate="many_to_one")
        .merge(tables["tournaments"][["TournamentID", "Tournament"]], on="TournamentID")
    )
    named = series.Stage.str.contains("qualifier", case=False) | series.Tournament.str.contains(
        "qualifier", case=False
    )
    series["Qualifier"] = named.map({True: "qualifier", False: "other"})
    series["Era"] = series.Season.map({s: era for era, seasons in ERAS.items() for s in seasons})
    games = tables["games"].merge(series, on="MatchID", validate="many_to_one")
    games["Team1Won"] = (games.Team1_Rounds > games.Team2_Rounds).astype(float)
    rounds = tables["rounds"][["GameID", "Team1_RoundWon"]].merge(
        games[["GameID", "Season", "Era", "Qualifier", "MatchType"]], on="GameID"
    )
    return games, rounds


def shares(games, rounds, by):
    """One row per group: maps, Team 1's share of them, rounds, Team 1's share of them."""
    maps = games.groupby(by, observed=True).Team1Won.agg(["size", "mean"])
    played = rounds.groupby(by, observed=True).Team1_RoundWon.agg(["size", "mean"])
    table = maps.join(played, lsuffix="_maps", rsuffix="_rounds").reset_index()
    return [
        {
            **{column: row[column] for column in ([by] if isinstance(by, str) else by)},
            "maps": int(row["size_maps"]),
            "team1_map_share": round(float(row["mean_maps"]), 4),
            "rounds": int(row["size_rounds"]),
            "team1_round_share": round(float(row["mean_rounds"]), 4),
        }
        for row in table.to_dict("records")
    ]


def summary(tables, round_names=8):
    games, rounds = labelled(tables)
    common = games.MatchType.value_counts().index[:round_names]
    return {
        "by_season": shares(games, rounds, "Season"),
        "by_era_and_stage_kind": shares(games, rounds, ["Era", "Qualifier"]),
        "by_commonest_round_names": sorted(
            shares(
                games[games.MatchType.isin(common)],
                rounds[rounds.MatchType.isin(common)],
                "MatchType",
            ),
            key=lambda row: -row["maps"],
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("build", type=Path, help="The directory scripts.build_vct wrote.")
    args = parser.parse_args(argv)
    tables, report = load(args.build)
    print(json.dumps({"source_revision": report["revision"], **summary(tables)}, indent=2))


if __name__ == "__main__":
    main()
