"""Explicit feature allowlists: data unavailable at prediction time cannot enter implicitly."""

import numpy as np
import pandas as pd

ROUND_CAT = ["Map", "Team1_Side", "Phase"]
ROUND_NUM = ["RoundNumber", "Team1_PreScore", "Team2_PreScore", "ScoreDiff", "PreviousWin"]
# Buy-phase values: what each team bought for the round and what it kept. Known before the
# round is played (docs/data-audit-vct.md, question 6). The four values are the inputs; the
# three differences are computed from them.
ECONOMY_VALUES = [
    "Team1_LoadoutValue",
    "Team2_LoadoutValue",
    "Team1_RemainingCredits",
    "Team2_RemainingCredits",
]
ECONOMY_DIFFS = ["LoadoutDiff", "RemainingCreditsDiff", "BuyClassDiff"]
ECONOMY_PAIRS = [
    ("Team1_LoadoutValue", "Team2_LoadoutValue"),
    ("Team1_RemainingCredits", "Team2_RemainingCredits"),
]
ROUND_ECONOMY = ECONOMY_VALUES + ECONOMY_DIFFS
# Buy class from loadout value, the bands the build uses in every season:
# eco under 5,000, semi-eco from 5,000, semi-buy from 10,000, full-buy from 20,000.
BUY_CLASS_FLOORS = (5_000, 10_000, 20_000)
BUY_LEVELS = {"eco": 0, "semi-eco": 1, "semi-buy": 2, "full-buy": 3}
ROUND_HISTORY_DIFFS = [
    "RecentWinDiff3",
    "RecentWinDiff5",
    "PreviousStreak",
    "HalfScoreDiff",
    "HistoricalEloDiff",
    "HistoricalMapEloDiff",
    "HistoricalExperienceDiff",
]
PLAYER_CAT = ["Agent", "Map", "LengthBand"]
PLAYER_NUM = [
    "KPR",
    "DPR",
    "APR",
    "ADR",
    "FKPR",
    "FDPR",
    "ClutchRate",
    "ObjectiveRate",
    "HS_Percent",
]
COMPONENTS = ["Combat", "Openings", "Damage", "Assists", "Objectives", "Clutches"]


def round_features(raw):
    r = raw.sort_values(["GameID", "RoundNumber"]).copy()
    x = r[["Map", "RoundNumber", "Team1_PreScore", "Team2_PreScore", "Team1_Side"]].copy()
    x["ScoreDiff"] = x.Team1_PreScore - x.Team2_PreScore
    x["PreviousWin"] = r.groupby("GameID").Team1_RoundWon.shift(1).fillna(0.5)
    x["Phase"] = np.select(
        [x.RoundNumber <= 12, x.RoundNumber <= 24],
        ["first_half", "second_half"],
        default="overtime",
    )
    x[ROUND_CAT] = x[ROUND_CAT].fillna("unknown")
    return x.reindex(raw.index)[ROUND_CAT + ROUND_NUM]


def buy_level(loadout_value):
    """0 eco, 1 semi-eco, 2 semi-buy, 3 full-buy. Missing where the loadout value is."""
    value = pd.to_numeric(loadout_value, errors="coerce").astype("float64")
    level = pd.Series(np.digitize(value, BUY_CLASS_FLOORS), index=value.index, dtype="float64")
    return level.where(value.notna())


def economy_features(raw):
    """ROUND_ECONOMY for each row. A value that is absent stays missing: never zero.

    A frame without the economy columns, such as a request that does not send them, gets every
    column missing.
    """
    x = pd.DataFrame(index=raw.index)
    for column in ECONOMY_VALUES:
        if column in raw:
            x[column] = pd.to_numeric(raw[column], errors="coerce").astype("float64")
        else:
            x[column] = np.nan
    x["LoadoutDiff"] = x.Team1_LoadoutValue - x.Team2_LoadoutValue
    x["RemainingCreditsDiff"] = x.Team1_RemainingCredits - x.Team2_RemainingCredits
    x["BuyClassDiff"] = buy_level(x.Team1_LoadoutValue) - buy_level(x.Team2_LoadoutValue)
    return x[ROUND_ECONOMY]


def round_inputs(raw):
    """Every input of the round model: the round's state, then both teams' economy."""
    return round_features(raw).join(economy_features(raw))


def has_economy(x):
    """True where all four economy values are present."""
    present = [x[column].notna() for column in ECONOMY_VALUES if column in x]
    if len(present) < len(ECONOMY_VALUES):
        return pd.Series(False, index=x.index)
    return pd.concat(present, axis=1).all(axis=1)


def swap_round(x):
    swapped = x.copy()
    swapped["Team1_PreScore"] = x.Team2_PreScore
    swapped["Team2_PreScore"] = x.Team1_PreScore
    swapped["ScoreDiff"] = -x.ScoreDiff
    swapped["PreviousWin"] = 1 - x.PreviousWin
    for column in ROUND_HISTORY_DIFFS + ECONOMY_DIFFS:
        if column in x:
            swapped[column] = -x[column]
    for first, second in ECONOMY_PAIRS:
        if first in x and second in x:
            swapped[first], swapped[second] = x[second], x[first]
    swapped["Team1_Side"] = x.Team1_Side.map(
        {"attack": "defend", "defend": "attack", "unknown": "unknown"}
    ).fillna("unknown")
    return swapped


def player_features(p):
    """Per-round rates from one finished scoreboard row. A rate is missing where its count is."""
    x = p.copy()
    for col, name in [
        ("Kills", "KPR"),
        ("Deaths", "DPR"),
        ("Assists", "APR"),
        ("FirstKills", "FKPR"),
        ("FirstDeaths", "FDPR"),
    ]:
        x[name] = x[col] / x.NumRounds
    x["NetFirstEngagements"] = x.FKPR - x.FDPR
    # skipna=False: a player without the clutch counts has no clutch rate, not a rate of zero.
    x["ClutchRate"] = (
        x[["OnevOne", "OnevTwo", "OnevThree", "OnevFour", "OnevFive"]].sum(axis=1, skipna=False)
        / x.NumRounds
    )
    x["ObjectiveRate"] = (x.Plants + x.Defuses) / x.NumRounds
    x["MultiKillRate"] = (
        x[["Num_2Ks", "Num_3Ks", "Num_4Ks", "Num_5Ks"]].sum(axis=1, skipna=False) / x.NumRounds
    )
    x["KD"] = x.Kills / x.Deaths.clip(lower=1)
    x["LengthBand"] = pd.cut(
        x.NumRounds, [0, 18, 24, np.inf], labels=["short", "regulation", "overtime"]
    ).astype(str)
    x[PLAYER_CAT] = x[PLAYER_CAT].fillna("unknown")
    return x


def component_values(x):
    return pd.DataFrame(
        {
            "Combat": x.KPR - x.DPR,
            "Openings": x.FKPR - x.FDPR,
            "Damage": x.ADR,
            "Assists": x.APR,
            "Objectives": x.ObjectiveRate,
            "Clutches": x.ClutchRate,
        },
        index=x.index,
    )


def scoreboard_controls(x):
    """Other-nine-player controls are diagnostics, never the displayed individual index.

    Missing where any of the ten players has no value: a partial sum is not a total.
    """
    out = x.copy()
    for c in ["KPR", "DPR", "ADR"]:
        team = x.groupby(["GameID", "TeamSide"])[c].transform("sum", min_count=5)
        game = x.groupby("GameID")[c].transform("sum", min_count=10)
        out[f"Teammates_{c}"] = (team - x[c]) / 4
        out[f"Opponents_{c}"] = (game - team) / 5
    return out
