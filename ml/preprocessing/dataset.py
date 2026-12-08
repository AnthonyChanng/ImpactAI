"""The normalized VCT build (scripts.build_vct) as the three frames the models train on.

`Sequence` is the series' place in the order of play (ml.preprocessing.vct_order). The dataset
has no dates, so it stands wherever a date stood: every map of a series has the same value.
`GameSequence` orders the maps themselves.
"""

import numpy as np

from ml.preprocessing.vct_build import ECONOMY_COLUMNS, load

SPLITS = ("train", "validation", "test")
FRAMES = ("games", "players", "rounds")
# Scoreboard columns the build may leave empty. Kills, deaths and assists are never empty.
NULLABLE_STATS = [
    "ACS",
    "ADR",
    "HS_Percent",
    "FirstKills",
    "FirstDeaths",
    "Num_2Ks",
    "Num_3Ks",
    "Num_4Ks",
    "Num_5Ks",
    "OnevOne",
    "OnevTwo",
    "OnevThree",
    "OnevFour",
    "OnevFive",
    "Plants",
    "Defuses",
]


def plain(frame):
    """pandas' nullable integers as numpy types: float with NaN where a value is missing."""
    out = frame.copy()
    for column in out.columns[out.dtypes.eq("Int64")]:
        out[column] = out[column].astype("float64" if out[column].isna().any() else "int64")
    return out


def load_frames(directory, include_test=True):
    """{"games", "players", "rounds"} and the build's report.

    The files are checked against the report's hashes first. With `include_test=False` every row
    of a test series is dropped before anything is computed from the frames.
    """
    tables, report = load(directory)
    series = tables["matches"][["MatchID", "Season", "Split", "Sequence"]]
    games = tables["games"].rename(columns={"Sequence": "GameSequence"})
    games = games.merge(series, on="MatchID", validate="many_to_one")
    shared = games[["GameID", "MatchID", "Season", "Split", "Sequence", "GameSequence", "Map"]]
    players = tables["game_players"].merge(
        shared.join(games.NumRounds), on="GameID", validate="many_to_one"
    )
    rounds = tables["rounds"].merge(shared, on="GameID", validate="many_to_one")
    frames = {"games": games, "players": players, "rounds": rounds}
    for name, frame in frames.items():
        frame = plain(frame)
        if not include_test:
            frame = frame[frame.Split != "test"]
        frames[name] = frame.reset_index(drop=True)
    return frames, report


def split_summary(frames):
    """Per split: seasons, sizes, where it sits in the order, and how often Team 1 wins."""
    games, players, rounds = (frames[name] for name in FRAMES)
    out = {}
    for split in SPLITS:
        g, r = games[games.Split == split], rounds[rounds.Split == split]
        if g.empty:
            continue
        with_economy = r.Team1_LoadoutValue.notna()
        out[split] = {
            "seasons": sorted(int(season) for season in g.Season.unique()),
            "first_sequence": int(g.Sequence.min()),
            "last_sequence": int(g.Sequence.max()),
            "series": int(g.MatchID.nunique()),
            "games": len(g),
            "player_rows": int((players.Split == split).sum()),
            "rounds": len(r),
            "rounds_with_economy": int(with_economy.sum()),
            "team1_round_win_rate": float(r.Team1_RoundWon.mean()),
            "team1_round_win_rate_with_economy": float(r.Team1_RoundWon[with_economy].mean()),
            "team1_map_win_rate": float((g.GameWinnerSide == 1).mean()),
        }
    return out


def check_frames(frames, report=None):
    """Fail-closed checks of what the models assume, and the counts the importer compares.

    The build already enforces these. Checking again here means a model is never trained on
    frames that were filtered, joined or edited into something else on the way.
    """
    games, players, rounds = (frames[name] for name in FRAMES)
    errors = []

    def check(condition, message):
        if not bool(condition):
            errors.append(message)

    for name, frame in frames.items():
        check(frame.Split.isin(SPLITS).all(), f"{name}: unknown split")
        check(frame.groupby("MatchID").Split.nunique().max() == 1, f"{name}: series in two splits")
        check(
            frame.groupby("MatchID").Sequence.nunique().max() == 1,
            f"{name}: maps of a series have different sequences",
        )
    check(not games.GameID.duplicated().any(), "duplicate GameID")
    check(not games.GameSequence.duplicated().any(), "duplicate game sequence")
    check(games.groupby("Sequence").MatchID.nunique().max() == 1, "two series share a sequence")
    check(not players.duplicated(["GameID", "PlayerID"]).any(), "duplicate player-game")
    check(not rounds.duplicated(["GameID", "RoundNumber"]).any(), "duplicate round")
    for label, frame in (("players", players), ("rounds", rounds)):
        check(set(frame.GameID) == set(games.GameID), f"{label}: GameID coverage differs")
    order = games.groupby("Split").Sequence.agg(["min", "max"])
    for earlier, later in zip(SPLITS, SPLITS[1:]):
        if earlier in order.index and later in order.index:
            check(
                order.loc[earlier, "max"] < order.loc[later, "min"],
                f"{earlier} is not entirely before {later}",
            )
    sides = players.groupby(["GameID", "TeamSide"]).size().unstack(fill_value=0)
    check(set(sides.columns) == {1, 2} and sides.eq(5).all().all(), "not five players a side")
    winner = games.set_index("GameID").GameWinnerSide
    check(
        players.TeamWon.eq((players.TeamSide == players.GameID.map(winner)).astype(int)).all(),
        "player winner mapping inconsistent",
    )
    check(
        games.GameWinnerSide.eq(np.where(games.Team1_Rounds > games.Team2_Rounds, 1, 2)).all(),
        "game winner mapping inconsistent",
    )
    high = games[["Team1_Rounds", "Team2_Rounds"]].max(axis=1)
    low = games[["Team1_Rounds", "Team2_Rounds"]].min(axis=1)
    check(
        (((high == 13) & (low <= 11)) | ((high > 13) & (high - low == 2))).all(),
        "a final score is not a finished map",
    )
    check(games.NumRounds.eq(games.Team1_Rounds + games.Team2_Rounds).all(), "game length mismatch")
    check(players[["Kills", "Deaths", "Assists"]].notna().all().all(), "missing kills or deaths")
    check((players[NULLABLE_STATS].fillna(0) >= 0).all().all(), "negative scoreboard value")
    check(players.HS_Percent.dropna().between(0, 1).all(), "headshot share outside 0 to 1")
    ordered = rounds.sort_values(["GameID", "RoundNumber"])
    check(
        ordered.RoundNumber.eq(ordered.groupby("GameID").cumcount() + 1).all(),
        "round numbers are not consecutive",
    )
    check(ordered.Team1_RoundWon.isin([0, 1]).all(), "invalid round target")
    before = ordered.groupby("GameID").Team1_RoundWon.cumsum() - ordered.Team1_RoundWon
    check(ordered.Team1_PreScore.eq(before).all(), "team 1 pre-score is not the earlier rounds")
    check(
        ordered.Team2_PreScore.eq(ordered.RoundNumber - 1 - before).all(),
        "team 2 pre-score is not the earlier rounds",
    )
    last = ordered.groupby("GameID").last()
    check(
        last.RoundNumber.eq(last.index.map(games.set_index("GameID").NumRounds)).all(),
        "round count differs from the map's",
    )
    check(rounds.Team1_Side.isin(["attack", "defend"]).all(), "a round has no side")
    present = rounds[ECONOMY_COLUMNS].notna()
    check(present.all(axis=1).eq(present.any(axis=1)).all(), "a round has part of its economy")
    check((rounds[ECONOMY_COLUMNS[:4]].fillna(0) >= 0).all().all(), "negative economy value")

    missing = players[NULLABLE_STATS].isna()
    audit = {
        "schema_version": "2",
        "errors": errors,
        "warnings": [
            "The dataset has no dates. Series are ordered by a sequence built from tournament, "
            "stage and round names, with Match ID as the tie-break",
            "The order of two series from different regions in one league phase is not reliable",
            f"Rounds without economy: {int((~present.all(axis=1)).sum())} of {len(rounds)}; "
            "left missing, never zero",
            f"Player rows missing a scoreboard input: {int(missing.any(axis=1).sum())} of "
            f"{len(players)}; marked in their prediction records",
            "Team IDs and names change over time; observations keep the name used in each match",
        ],
        "counts": {name: len(frames[name]) for name in FRAMES},
        "series": int(games.MatchID.nunique()),
        "unique_players": int(players.PlayerID.nunique()),
        "splits": split_summary(frames),
        "team1_round_win_rate": float(rounds.Team1_RoundWon.mean()),
        "player_rows_missing": {c: int(n) for c, n in missing.sum().items()},
        "profiles": {
            "rounds": {"categories": {"Map": categories(rounds.Map)}},
            "players": {
                "categories": {"Map": categories(players.Map), "Agent": categories(players.Agent)}
            },
        },
    }
    if report is not None:
        audit["source_revision"] = report["revision"]
        audit["build_rows"] = report["rows"]
    return audit


def categories(values):
    return {str(name): int(count) for name, count in values.value_counts().items()}
