"""Readers and consistency checks for the VCT 2021-2026 match dataset.

The dataset is a set of CSVs scraped from VLR.gg, one directory per season. Its match files
carry no numeric identifiers: a map is identified by five names (KEY). Every value is read as
text, so nothing is coerced before a check has looked at it.

docs/data-audit-vct.md records what these checks found and why each rule here exists.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd

KEY = ["Tournament", "Stage", "Match Type", "Match Name", "Map"]
MATCH_KEY = KEY[:4]
ALL_MAPS = "All Maps"

# Name used here -> path below a season directory.
TABLES = {
    "scores": "matches/scores.csv",
    "maps_scores": "matches/maps_scores.csv",
    "maps_played": "matches/maps_played.csv",
    "overview": "matches/overview.csv",
    "eco_rounds": "matches/eco_rounds.csv",
    "win_loss_rounds": "matches/win_loss_methods_round_number.csv",
    "rounds_kills": "matches/rounds_kills.csv",
    "kills_stats": "matches/kills_stats.csv",
    "player_loadouts": "matches/player_loadouts.csv",
    "draft_phase": "matches/draft_phase.csv",
    "ids": "ids/tournaments_stages_matches_games_ids.csv",
    "players_ids": "ids/players_ids.csv",
    "teams_ids": "ids/teams_ids.csv",
}

REGULATION_HALF = 12
REGULATION_ROUNDS = 24
OTHER_SIDE = {"attack": "defend", "defend": "attack"}

# How a round was won tells which side won it, except for eliminations.
METHOD_WINNER_SIDE = {
    "Detonated": "attack",
    "Defused": "defend",
    "Time Expiry (No Plant)": "defend",
}

# Scoreboard columns a player row needs: the first group to be shown at all, the second for
# every input of the player model. Clutches, plants and defuses come from kills_stats.csv.
PLAYER_BASICS = ["Kills", "Deaths", "Assists", "Agents"]
PLAYER_DETAIL = ["Average Damage Per Round", "Headshot %", "First Kills", "First Deaths"]

KNOCKOUT_SIZE = {"Quarterfinals": 8, "Semifinals": 4, "Final": 2, "Finals": 2}
GROUP_ROUND = {"Opening": 1, "Winner's": 2, "Elimination": 2, "Decider": 3}
LAST = 10_000


def seasons(root):
    """Season years found under root, such as [2021, ..., 2026]."""
    found = []
    for path in Path(root).iterdir():
        name = path.name
        if path.is_dir() and name.startswith("vct_") and name[4:].isdigit():
            found.append(int(name[4:]))
    return sorted(found)


def read_table(root, season, name):
    """One table as text columns, or None if the season has no such file."""
    path = Path(root) / f"vct_{season}" / TABLES[name]
    if not path.is_file():
        return None
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    # player_loadouts names two columns differently from every other file.
    return frame.rename(columns={"Match": "Match Name", "Round": "Round Number"})


def parse_credits(values):
    """Credits as numbers. 2021-2022 write '3.9k'; later seasons write '3900.0'."""
    text = pd.Series(values, dtype="string").str.strip()
    thousands = text.str.endswith("k").fillna(False).to_numpy(dtype=bool)
    number = pd.to_numeric(text.str.removesuffix("k"), errors="coerce").astype(float)
    return (number * np.where(thousands, 1000.0, 1.0)).round(1)


def clean_maps(maps_scores):
    """maps_scores.csv with numeric scores and a `usable` flag.

    Exact duplicate rows are dropped. A row is not usable when:
    - its key still occurs more than once (`ambiguous_key`): the same teams met twice in one
      bracket slot, so the two maps' rows in the other files cannot be told apart;
    - it has no map name (`no_map_name`): a forfeit or a map that was never recorded;
    - it belongs to a showmatch (`showmatch`): an exhibition with mixed teams.
    """
    maps = maps_scores.drop_duplicates().copy()
    maps["ambiguous_key"] = maps.duplicated(KEY, keep=False)
    maps["no_map_name"] = maps.Map.str.strip() == ""
    maps["showmatch"] = maps.Stage.str.strip().str.casefold() == "showmatch"
    maps["usable"] = ~(maps.ambiguous_key | maps.no_map_name | maps.showmatch)
    for team in ("a", "b"):
        name = f"Team {team.upper()}"
        maps[f"{team}_score"] = pd.to_numeric(maps[f"{name} Score"], errors="coerce")
        # Despite their names these two columns are half scores, not side scores: for Team A
        # "Attacker" holds rounds 1-12 and for Team B it holds rounds 13-24.
        maps[f"{team}_attacker_column"] = pd.to_numeric(
            maps[f"{name} Attacker Score"], errors="coerce"
        )
        maps[f"{team}_defender_column"] = pd.to_numeric(
            maps[f"{name} Defender Score"], errors="coerce"
        )
        maps[f"{team}_overtime"] = pd.to_numeric(
            maps[f"{name} Overtime Score"], errors="coerce"
        ).fillna(0)
    maps["total_rounds"] = maps.a_score + maps.b_score
    maps["parts_add_up"] = (
        maps.a_score == maps.a_attacker_column + maps.a_defender_column + maps.a_overtime
    ) & (maps.b_score == maps.b_attacker_column + maps.b_defender_column + maps.b_overtime)
    return maps


def round_winners(frame):
    """One row per (map key, round) from a file with a Win and a Loss row per round.

    Works for win_loss_methods_round_number.csv and eco_rounds.csv. `well_formed` is False for
    a round that does not have exactly one winner row and one loser row.
    """
    rows = frame.copy()
    rows["round"] = pd.to_numeric(rows["Round Number"], errors="coerce")
    index = KEY + ["round"]
    counts = (
        rows.assign(win=rows.Outcome == "Win", loss=rows.Outcome == "Loss")
        .groupby(index, sort=False, dropna=False)[["win", "loss"]]
        .sum()
        .reset_index()
    )
    keep = ["Team"] + (["Method"] if "Method" in rows else [])
    winners = rows[rows.Outcome == "Win"].drop_duplicates(index)[index + keep]
    losers = rows[rows.Outcome == "Loss"].drop_duplicates(index)[index + ["Team"]]
    winners = winners.rename(columns={"Team": "winner", "Method": "method"})
    out = counts.merge(winners, "left", index)
    out = out.merge(losers.rename(columns={"Team": "loser"}), "left", index)
    out["well_formed"] = (out.win == 1) & (out.loss == 1) & out["round"].notna()
    return out.drop(columns=["win", "loss"])


def summarize_rounds(rounds, maps):
    """Per map: do the rebuilt rounds agree with the map's recorded score?

    `rounds` comes from round_winners and `maps` from clean_maps. Returns one row per usable
    map that has any round, with `sequence_ok` True when rounds 1..N are all present and well
    formed, both winners are the map's two teams, and each team's wins equal its recorded
    score, in total and in overtime.
    """
    usable = maps[maps.usable]
    merged = rounds.merge(usable[KEY + ["Team A", "Team B"]], "inner", KEY)
    a_won = merged.winner == merged["Team A"]
    b_won = merged.winner == merged["Team B"]
    first = merged["round"] <= REGULATION_HALF
    extra = merged["round"] > REGULATION_ROUNDS
    merged = merged.assign(
        a_won=a_won,
        b_won=b_won,
        a_first_half=a_won & first,
        a_second_half=a_won & ~first & ~extra,
        a_extra=a_won & extra,
        b_first_half=b_won & first,
        b_second_half=b_won & ~first & ~extra,
        b_extra=b_won & extra,
        outsider=~(a_won | b_won),
        malformed=~merged.well_formed,
    )
    per_map = merged.groupby(KEY, sort=False).agg(
        rounds=("round", "size"),
        first_round=("round", "min"),
        last_round=("round", "max"),
        a_wins=("a_won", "sum"),
        b_wins=("b_won", "sum"),
        a_first_half=("a_first_half", "sum"),
        a_second_half=("a_second_half", "sum"),
        a_extra=("a_extra", "sum"),
        b_first_half=("b_first_half", "sum"),
        b_second_half=("b_second_half", "sum"),
        b_extra=("b_extra", "sum"),
        outsiders=("outsider", "sum"),
        malformed=("malformed", "sum"),
    )
    per_map = per_map.reset_index().merge(usable, "left", KEY)
    per_map["contiguous"] = (
        (per_map.first_round == 1)
        & (per_map.last_round == per_map.rounds)
        & (per_map.malformed == 0)
    )
    per_map["totals_ok"] = (
        (per_map.a_wins == per_map.a_score)
        & (per_map.b_wins == per_map.b_score)
        & (per_map.outsiders == 0)
    )
    per_map["overtime_ok"] = (per_map.a_extra == per_map.a_overtime) & (
        per_map.b_extra == per_map.b_overtime
    )
    per_map["sequence_ok"] = per_map.contiguous & per_map.totals_ok & per_map.overtime_ok
    return per_map


def first_side_by_method(rounds, maps):
    """Team A's side in rounds 1-12 of each map, read from how rounds were won.

    A detonation is an attacking win; a defuse or a timeout without a plant is a defending
    win. Each such regulation round says which side Team A was on, and so which side it
    started on. Returns one row per map with `first_side_a` ('attack', 'defend', or 'conflict'
    when rounds disagree) and `telling_rounds`. A map won only by eliminations has no row.
    """
    usable = maps.loc[maps.usable, KEY + ["Team A", "Team B"]]
    rows = rounds.merge(usable, "inner", KEY)
    rows = rows[
        (rows["round"] <= REGULATION_ROUNDS)
        & rows.method.isin(list(METHOD_WINNER_SIDE))
        & ((rows.winner == rows["Team A"]) | (rows.winner == rows["Team B"]))
    ]
    winner_side = rows.method.map(METHOD_WINNER_SIDE)
    a_side = winner_side.where(rows.winner == rows["Team A"], winner_side.map(OTHER_SIDE))
    started = a_side.where(rows["round"] <= REGULATION_HALF, a_side.map(OTHER_SIDE))
    votes = rows.assign(started=started).groupby(KEY, sort=False).started
    votes = votes.agg(["nunique", "first", "size"]).reset_index()
    votes["first_side_a"] = votes["first"].where(votes["nunique"] == 1, "conflict")
    votes = votes.rename(columns={"size": "telling_rounds"})
    return votes[KEY + ["first_side_a", "telling_rounds"]]


def round_side(first_side, round_number):
    """A team's side in each round, given its side in rounds 1-12.

    Sides swap after round 12. In overtime they swap every round, and round 25 is played on
    the first-half sides. A first side other than 'attack' or 'defend' is returned unchanged.
    """
    first = pd.Series(first_side).reset_index(drop=True)
    number = pd.Series(round_number).reset_index(drop=True)
    overtime = number > REGULATION_ROUNDS
    swapped = (~overtime & (number > REGULATION_HALF)) | (overtime & (number % 2 == 0))
    return first.where(~swapped, first.map(lambda side: OTHER_SIDE.get(side, side)))


def economy_coverage(economy, methods, rebuilt):
    """Per rebuilt map: which rounds eco_rounds.csv covers, and whether it names the winners.

    `economy` and `methods` come from round_winners; `rebuilt` holds the maps whose rounds
    passed summarize_rounds. `coverage` is 'all' when every round is present, 'regulation'
    when a map that went to overtime has exactly rounds 1-24, and 'partial' otherwise.
    `agrees` is True when every economy round is well formed and names the same winner as
    the win-method file.
    """
    index = KEY + ["round"]
    both = economy.merge(methods[index + ["winner"]], "left", index, suffixes=("", "_methods"))
    both["same"] = both.well_formed & (both.winner == both.winner_methods)
    per_map = both.groupby(KEY, sort=False).agg(
        economy_rounds=("round", "size"),
        first_round=("round", "min"),
        last_round=("round", "max"),
        agrees=("same", "all"),
    )
    per_map = per_map.reset_index().merge(rebuilt[KEY + ["total_rounds"]], "inner", KEY)
    contiguous = (per_map.first_round == 1) & (per_map.last_round == per_map.economy_rounds)
    went_to_overtime = per_map.total_rounds > REGULATION_ROUNDS
    per_map["coverage"] = np.select(
        [
            contiguous & (per_map.economy_rounds == per_map.total_rounds),
            contiguous & went_to_overtime & (per_map.economy_rounds == REGULATION_ROUNDS),
        ],
        ["all", "regulation"],
        default="partial",
    )
    return per_map[KEY + ["economy_rounds", "total_rounds", "agrees", "coverage"]]


def scoreboard_summary(overview, kills_stats, maps):
    """Per map: is the ten-player scoreboard complete enough to use?

    `ten_players`: ten distinct players, five on each of the map's two teams.
    `basics_ok`: also kills, deaths, assists and an agent for all ten.
    `full_ok`: also damage, headshots, first kills and first deaths for all ten, and a
    kills_stats.csv row (clutches, plants, defuses) for all ten.
    """
    rows = overview[(overview.Map != ALL_MAPS) & (overview.Side == "both")]
    rows = rows.merge(maps.loc[maps.usable, KEY + ["Team A", "Team B"]], "inner", KEY)
    extra = kills_stats.loc[kills_stats.Map != ALL_MAPS, KEY + ["Player"]].drop_duplicates()
    rows = rows.merge(extra.assign(kill_stats=1), "left", KEY + ["Player"])
    rows = rows.assign(
        on_a=rows.Team == rows["Team A"],
        on_b=rows.Team == rows["Team B"],
        basics=(rows[PLAYER_BASICS] != "").all(axis=1),
        detail=(rows[PLAYER_DETAIL] != "").all(axis=1),
        kill_stats=rows.kill_stats.notna(),
    )
    per_map = rows.groupby(KEY, sort=False).agg(
        players=("Player", "size"),
        distinct=("Player", "nunique"),
        on_a=("on_a", "sum"),
        on_b=("on_b", "sum"),
        basics=("basics", "all"),
        detail=("detail", "all"),
        kill_stats=("kill_stats", "all"),
    )
    per_map = per_map.reset_index()
    per_map["ten_players"] = (
        (per_map.players == 10)
        & (per_map.distinct == 10)
        & (per_map.on_a == 5)
        & (per_map.on_b == 5)
    )
    per_map["basics_ok"] = per_map.ten_players & per_map.basics
    per_map["full_ok"] = per_map.basics_ok & per_map.detail & per_map.kill_stats
    return per_map[KEY + ["players", "ten_players", "basics_ok", "full_ok"]]


def bracket_positions(match_type):
    """Where a match sits in its bracket, as (track, group, rank) triples.

    Within one tournament stage, track and group, a match with a lower rank is played before
    one with a higher rank. A grand final closes several tracks, so it returns several
    triples. A name that fits no rule, such as a round-robin 'Group A', returns [].
    """
    name = re.sub(r"\s+", " ", match_type.strip())
    group = ""
    if lettered := re.fullmatch(r"(.*?) \(([A-Z])\)", name):
        name, group = lettered.group(1), lettered.group(2)
    name = name.replace("Group Stage: ", "").replace("Bracket ", "")
    name = name.replace("Quarter Finals", "Quarterfinals").replace("Semi Finals", "Semifinals")
    if name in GROUP_ROUND:
        return [("group", group, GROUP_ROUND[name])]
    if week := re.fullmatch(r"Week (\d+)", name):
        return [("week", "", int(week.group(1)))]
    if numbered := re.fullmatch(r"Round (\d+)(?: \(\d+-\d+\))?", name):
        return [("numbered round", "", int(numbered.group(1)))]
    if name in ("Grand Final", "Grand Finals"):
        return [
            ("knockout", "", -2),
            ("upper knockout", "", -1),
            ("upper numbered", "", LAST),
            ("lower numbered", "", LAST),
        ]
    for prefix, track in (("Upper ", "upper knockout"), ("", "knockout")):
        if not name.startswith(prefix):
            continue
        rest = name[len(prefix) :]
        if size := re.fullmatch(r"Round of (\d+)", rest):
            return [(track, "", -int(size.group(1)))]
        if rest in KNOCKOUT_SIZE:
            return [(track, "", -KNOCKOUT_SIZE[rest])]
        if prefix and (numbered := re.fullmatch(r"Round (\d+)", rest)):
            return [("upper numbered", "", int(numbered.group(1)))]
    if lower := re.fullmatch(r"Lower Round (\d+)", name):
        return [("lower numbered", "", int(lower.group(1)))]
    if name in ("Lower Final", "Lower Finals"):
        return [("lower numbered", "", LAST - 1)]
    return []
