"""Audit the VCT 2021-2026 dataset before it replaces the current source data.

Usage:
    python -I -m scripts.audit_vct data/vct --current data/source

It reads the CSVs, changes nothing, and writes docs/data-audit-vct.json. The report's sections
follow the questions in docs/data-audit-vct.md, which explains each number. The dataset is
downloaded data, so run Python isolated (-I). --current names the directory of the dataset
the app uses today; its dated games overlap the 2021 season and serve as ground truth.
"""

import argparse
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from ml.preprocessing.vct import (
    ALL_MAPS,
    KEY,
    MATCH_KEY,
    METHOD_WINNER_SIDE,
    OTHER_SIDE,
    PLAYER_BASICS,
    PLAYER_DETAIL,
    REGULATION_ROUNDS,
    TABLES,
    bracket_positions,
    clean_maps,
    economy_coverage,
    first_side_by_method,
    parse_credits,
    read_table,
    round_side,
    round_winners,
    scoreboard_summary,
    seasons,
    summarize_rounds,
)

# Seasons whose outcomes may be studied now. Later seasons are held out for model evaluation,
# so the economy checks, which look at who won each round, must not read them.
DEVELOPMENT_SEASONS = (2021, 2022, 2023, 2024)
PROPOSED_SPLIT = {"train": (2021, 2022, 2023, 2024), "validation": (2025,), "test": (2026,)}

DETAIL_FILES = (
    "overview",
    "kills_stats",
    "win_loss_rounds",
    "eco_rounds",
    "rounds_kills",
    "player_loadouts",
)
STAT_COLUMNS = [
    "Rating",
    "Average Combat Score",
    "Kill, Assist, Trade, Survive %",
    *PLAYER_BASICS,
    *PLAYER_DETAIL,
]
STAGE_ORDER = [
    ("Group Stage", "Playoffs"),
    ("Regular Season", "Playoffs"),
    ("League Play", "Playoffs"),
    ("Swiss Stage", "Playoffs"),
    ("Open Qualifier", "Closed Qualifier"),
    ("Open Qualifier", "Main Event"),
    ("Closed Qualifier", "Main Event"),
]
LEAGUE = re.compile(
    r"^(?:Champions Tour|VCT) \d{4}: (Americas|EMEA|Pacific|China) (Kickoff|Stage 1|Stage 2)$"
)
LEAGUE_RANK = {"Kickoff": 0, "Stage 1": 1, "Stage 2": 2}
CHALLENGERS = re.compile(r"^Champions Tour (.+?) Stage (\d): Challengers(?: (\d))?$")
CHAMPIONS = re.compile(r"^Valorant Champions \d{4}$")
# New scoreboard column, current dataset column, factor that puts the current value in the
# new column's unit.
CURRENT_STATS = [
    ("Kills", "Kills", 1),
    ("Deaths", "Deaths", 1),
    ("Assists", "Assists", 1),
    ("Average Combat Score", "ACS", 1),
    ("Average Damage Per Round", "ADR", 1),
    ("First Kills", "FirstKills", 1),
    ("First Deaths", "FirstDeaths", 1),
    ("Headshot %", "HS_Percent", 100),
]
CURRENT_KILL_STATS = [
    ("2k", "Num_2Ks"),
    ("3k", "Num_3Ks"),
    ("4k", "Num_4Ks"),
    ("5k", "Num_5Ks"),
    ("1v1", "OnevOne"),
    ("1v2", "OnevTwo"),
    ("1v3", "OnevThree"),
    ("1v4", "OnevFour"),
    ("1v5", "OnevFive"),
    ("Econ", "Econ"),
    ("Spike Plants", "Plants"),
    ("Spike Defuses", "Defuses"),
]


def pct(part, whole):
    return round(100 * part / whole, 2) if whole else None


def number(values):
    return pd.to_numeric(values, errors="coerce")


def tally(values):
    counts = pd.Series(values).value_counts()
    return {str(key): int(counts[key]) for key in sorted(counts.index, key=str)}


def order_violations(rank, value):
    """Pairs whose rank says 'first' but whose value says 'later': (pairs, violations)."""
    rank, value = np.asarray(rank), np.asarray(value)
    earlier = rank[:, None] < rank[None, :]
    return int(earlier.sum()), int((earlier & (value[:, None] > value[None, :])).sum())


def add_counts(total, part):
    """Add a nested dict of counts into another, key by key."""
    for key, value in part.items():
        if isinstance(value, dict):
            add_counts(total.setdefault(key, {}), value)
        else:
            total[key] = total.get(key, 0) + value
    return total


def load_season(root, season):
    tables = {name: read_table(root, season, name) for name in TABLES}
    tables["maps"] = clean_maps(tables["maps_scores"])
    return tables


def scoreboard_rows(t):
    """The whole-map scoreboard rows of usable maps: one per player per map."""
    rows = t["overview"][(t["overview"].Map != ALL_MAPS) & (t["overview"].Side == "both")]
    return rows.merge(t["maps"].loc[t["maps"].usable, KEY], "inner", KEY)


# Question 1: keys and joins.


def keys_and_joins(season, t, all_ids):
    raw, maps, ids = t["maps_scores"], t["maps"], t["ids"]
    usable = maps[maps.usable]
    every_key = maps[KEY].drop_duplicates()
    joined = usable.merge(ids.drop_duplicates(KEY, keep=False), "inner", KEY)
    unplayed = ids[KEY].drop_duplicates().merge(every_key, "left", KEY, indicator=True)
    unplayed = unplayed.loc[unplayed._merge == "left_only", KEY]
    drafted = t["maps_played"][KEY].drop_duplicates()
    listed = all_ids[all_ids.Year == str(season)]

    series = t["scores"].drop_duplicates(MATCH_KEY, keep=False)
    recorded = usable.groupby(MATCH_KEY).size().rename("recorded").reset_index()
    series = series.merge(recorded, "left", MATCH_KEY)
    maps_recorded = series.recorded.fillna(0)
    series_score = number(series["Team A Score"]) + number(series["Team B Score"])
    equal = series_score == maps_recorded
    round_score = ~equal & (maps_recorded == 1) & (series_score >= 13)

    files = {}
    for name in DETAIL_FILES:
        if t[name] is None:
            files[name] = None
            continue
        keys = t[name].loc[t[name].Map != ALL_MAPS, KEY].drop_duplicates()
        unknown = keys.merge(every_key, "left", KEY, indicator=True)
        with_rows = len(usable[KEY].merge(keys, "inner", KEY))
        files[name] = {
            "usable_maps_with_rows": with_rows,
            "percent_of_usable_maps": pct(with_rows, len(usable)),
            "map_keys_absent_from_maps_scores": int((unknown._merge == "left_only").sum()),
        }
    ambiguous = maps[maps.ambiguous_key]
    out = {
        "maps_scores_rows": len(raw),
        "exact_duplicate_rows": int(raw.duplicated().sum()),
        "keys_naming_more_than_one_map": len(ambiguous.drop_duplicates(KEY)),
        "rows_with_such_a_key": len(ambiguous),
        "rows_without_a_map_name": int(maps.no_map_name.sum()),
        "showmatch_rows": int(maps.showmatch.sum()),
        "usable_maps": len(usable),
        "usable_maps_whose_score_parts_add_up": int(usable.parts_add_up.sum()),
        "ids_rows": len(ids),
        "ids_rows_sharing_a_key": int(ids.duplicated(KEY, keep=False).sum()),
        "ids_distinct_match_ids": int(ids["Match ID"].nunique()),
        "usable_maps_with_exactly_one_game_id": len(joined),
        "percent_of_usable_maps_with_a_game_id": pct(len(joined), len(usable)),
        "ids_keys_absent_from_maps_scores": len(unplayed),
        "of_those_listed_in_maps_played": len(unplayed.merge(drafted, "inner", KEY)),
        "series_in_scores": len(t["scores"]),
        "series_checked": len(series),
        "series_whose_score_equals_maps_recorded": int(equal.sum()),
        "single_map_series_scored_in_rounds": int(round_score.sum()),
        "series_with_other_mismatches": int((~equal & ~round_score).sum()),
        "all_ids_rows_for_the_season": len(listed),
        "season_game_ids_found_in_all_ids": int(ids["Game ID"].isin(set(all_ids["Game ID"])).sum()),
        "tournaments_in_the_season_ids_file": int(ids.Tournament.nunique()),
        "tournaments_absent_from_all_ids": sorted(set(ids.Tournament) - set(listed.Tournament)),
        "files": files,
    }
    return out, joined


# Question 2: rounds and sides.


def rounds_and_sides(t):
    maps = t["maps"]
    usable = maps[maps.usable]
    methods = round_winners(t["win_loss_rounds"])
    summary = summarize_rounds(methods, maps)
    failed = summary[~summary.sequence_ok]
    rebuilt = summary[summary.sequence_ok]
    rebuilt = rebuilt.merge(first_side_by_method(methods, maps), "left", KEY)
    sided = rebuilt[rebuilt.first_side_a.isin(["attack", "defend"])]

    economy = round_winners(t["eco_rounds"])
    coverage = economy_coverage(economy, methods, rebuilt)
    good = coverage[coverage.agrees & coverage.coverage.isin(["all", "regulation"])]
    index = KEY + ["round"]
    shared = economy.merge(methods, "inner", index, suffixes=("_economy", "_methods"))
    shared = shared[shared.well_formed_economy & shared.well_formed_methods]

    extra = methods.merge(sided[KEY + ["Team A", "first_side_a"]], "inner", KEY)
    extra = extra[
        (extra["round"] > REGULATION_ROUNDS) & extra.method.isin(list(METHOD_WINNER_SIDE))
    ]
    winner_side = extra.method.map(METHOD_WINNER_SIDE)
    a_side = winner_side.where(extra.winner == extra["Team A"], winner_side.map(OTHER_SIDE))
    by_rule = round_side(extra.first_side_a, extra["round"])
    several = rebuilt.telling_rounds >= 2
    out = {
        "win_method_file": {
            "usable_maps": len(usable),
            "maps_with_rounds": len(summary),
            "maps_rebuilt": len(rebuilt),
            "percent_of_usable_maps": pct(len(rebuilt), len(usable)),
            "rounds_in_rebuilt_maps": int(rebuilt.total_rounds.sum()),
            "overtime_maps_among_usable": int((usable.total_rounds > REGULATION_ROUNDS).sum()),
            "overtime_maps_rebuilt": int((rebuilt.total_rounds > REGULATION_ROUNDS).sum()),
            "failed_rounds_missing_or_malformed": int((~failed.contiguous).sum()),
            "failed_wins_differ_from_score": int((failed.contiguous & ~failed.totals_ok).sum()),
            "failed_only_overtime_split": int(
                (failed.contiguous & failed.totals_ok & ~failed.overtime_ok).sum()
            ),
        },
        "economy_file": {
            "rounds_in_both_files": len(shared),
            "rounds_with_the_same_winner": int(
                (shared.winner_economy == shared.winner_methods).sum()
            ),
            "rebuilt_maps_with_economy_rounds": len(coverage),
            "of_those_agreeing_on_every_winner": int(coverage.agrees.sum()),
            "agreeing_and_covering_every_round": int((good.coverage == "all").sum()),
            "agreeing_and_covering_regulation_only": int((good.coverage == "regulation").sum()),
            "overtime_maps_with_overtime_economy": int(
                ((good.coverage == "all") & (good.total_rounds > REGULATION_ROUNDS)).sum()
            ),
            "maps_with_usable_economy": len(good),
            "rounds_with_usable_economy": int(good.economy_rounds.sum()),
        },
        "half_scores": {
            "rebuilt_maps": len(rebuilt),
            "team_a_attacker_column_equals_its_first_half_wins": int(
                (rebuilt.a_attacker_column == rebuilt.a_first_half).sum()
            ),
            "team_a_defender_column_equals_its_second_half_wins": int(
                (rebuilt.a_defender_column == rebuilt.a_second_half).sum()
            ),
            "team_b_attacker_column_equals_its_second_half_wins": int(
                (rebuilt.b_attacker_column == rebuilt.b_second_half).sum()
            ),
            "team_b_defender_column_equals_its_first_half_wins": int(
                (rebuilt.b_defender_column == rebuilt.b_first_half).sum()
            ),
        },
        "sides": {
            "rebuilt_maps_with_no_telling_round": int(rebuilt.first_side_a.isna().sum()),
            "rebuilt_maps_with_a_telling_round": int(rebuilt.first_side_a.notna().sum()),
            "maps_with_two_or_more_telling_rounds": int(several.sum()),
            "of_those_with_all_rounds_agreeing": int(
                (several & (rebuilt.first_side_a != "conflict")).sum()
            ),
            "maps_with_conflicting_rounds": int((rebuilt.first_side_a == "conflict").sum()),
            "maps_with_winner_and_side_for_every_round": len(sided),
            "percent_of_usable_maps": pct(len(sided), len(usable)),
            "rounds_in_those_maps": int(sided.total_rounds.sum()),
            "team_a_started_on_attack": int((sided.first_side_a == "attack").sum()),
            "team_a_started_on_defense": int((sided.first_side_a == "defend").sum()),
            "overtime_rounds_with_a_telling_method": len(extra),
            "of_those_on_the_side_the_overtime_rule_gives": int(
                (a_side.to_numpy() == by_rule.to_numpy()).sum()
            ),
            "loadouts": loadout_sides(t, sided),
        },
    }
    return out, {"methods": methods, "rebuilt": rebuilt, "sided": sided, "economy": good}


def loadout_sides(t, sided):
    """player_loadouts.csv states each player's side per round: an independent check."""
    loadouts = t["player_loadouts"]
    if loadouts is None:
        return None
    rows = loadouts.assign(round=number(loadouts["Round Number"]))
    per_team = rows.groupby(KEY + ["round", "Team"], sort=False).Side
    per_team = per_team.agg(["nunique", "first", "size"]).reset_index()
    clean = per_team[(per_team["nunique"] == 1) & (per_team["size"] == 5)]
    a = clean.merge(sided[KEY + ["Team A", "first_side_a", "total_rounds"]], "inner", KEY)
    a = a[a.Team == a["Team A"]]
    a = a.assign(side=a["first"].map({"Attack": "attack", "Defense": "defend"}))
    opening = a.loc[a["round"] == 1, KEY + ["side", "first_side_a"]]
    a = a.merge(opening[KEY + ["side"]].rename(columns={"side": "opening"}), "inner", KEY)
    follows = a.side.to_numpy() == round_side(a.opening, a["round"]).to_numpy()
    as_voted = a.side.to_numpy() == round_side(a.first_side_a, a["round"]).to_numpy()
    extra = (a["round"] > REGULATION_ROUNDS).to_numpy()
    per_map = a.groupby(KEY, sort=False).agg(
        rounds=("round", "size"), total=("total_rounds", "first")
    )
    listed = loadouts[KEY].drop_duplicates()
    return {
        "maps_with_loadouts": len(listed),
        "loadout_maps_per_series": tally(listed.groupby(MATCH_KEY).size()),
        "team_rounds_listed": len(per_team),
        "of_those_with_five_players_on_one_side": len(clean),
        "maps_compared": len(per_map),
        "of_those_with_every_round_listed": int((per_map.rounds == per_map.total).sum()),
        "maps_where_round_1_side_matches_win_methods": int(
            (opening.side == opening.first_side_a).sum()
        ),
        "rounds_compared": len(a),
        "rounds_matching_sides_from_win_methods": int(as_voted.sum()),
        "rounds_following_the_side_rule_from_round_1": int(follows.sum()),
        "overtime_rounds_compared": int(extra.sum()),
        "overtime_rounds_following_the_side_rule": int((follows & extra).sum()),
    }


# Question 3: time order.


def season_series(season, t):
    """One row per series that has a VLR match ID."""
    per_match = t["ids"].drop_duplicates(MATCH_KEY)[MATCH_KEY + ["Match ID"]]
    series = t["scores"].drop_duplicates(MATCH_KEY, keep=False)
    series = series.merge(per_match, "inner", MATCH_KEY)
    series = series.assign(season=season, match_id=number(series["Match ID"]))
    series = series.dropna(subset=["match_id"]).astype({"match_id": "int64"})
    return series[MATCH_KEY + ["Team A", "Team B", "season", "match_id"]]


def map_order_in_series(t, joined):
    """Do game IDs rise in the order the maps were picked, with the decider last?"""
    picks = t["draft_phase"][t["draft_phase"].Action == "pick"]
    picks = picks.assign(pick=picks.groupby(MATCH_KEY).cumcount())[KEY + ["pick"]]
    games = joined.assign(game_id=number(joined["Game ID"]))[KEY + ["Match ID", "game_id"]]
    played = games.merge(picks.drop_duplicates(KEY), "left", KEY)
    drafted = played.groupby("Match ID").pick.transform(lambda group: group.notna().any())
    played = played[drafted.astype(bool)]
    picked = played.dropna(subset=["pick"]).sort_values(["Match ID", "pick"])
    by_series = picked.groupby("Match ID").game_id
    rising = by_series.agg(lambda group: bool((group.diff().dropna() > 0).all())).astype(bool)
    several = by_series.size() >= 2
    deciders = played[played.pick.isna()]
    last = played.groupby("Match ID").game_id.transform("max")
    return {
        "series_with_two_or_more_picked_maps_played": int(several.sum()),
        "of_those_with_game_ids_rising_in_pick_order": int((rising & several).sum()),
        "decider_maps_played": len(deciders),
        "of_those_with_the_highest_game_id": int((deciders.game_id == last[deciders.index]).sum()),
    }


def season_boundaries(series):
    spans = series.groupby("season").match_id.agg(["min", "max"])
    out = {}
    for earlier, later in zip(spans.index[:-1], spans.index[1:]):
        above = series[(series.season == earlier) & (series.match_id > spans.loc[later, "min"])]
        out[f"{earlier}_to_{later}"] = {
            "highest_id_in_the_earlier_season": int(spans.loc[earlier, "max"]),
            "lowest_id_in_the_later_season": int(spans.loc[later, "min"]),
            "earlier_season_series_with_a_higher_id": len(above),
        }
    return out


def placed_in_brackets(series):
    """One row per (series, bracket track) whose name fixes its place in the bracket."""
    rows = []
    columns = ["season", "Tournament", "Stage", "Match Type", "Team A", "Team B", "match_id"]
    for season, tournament, stage, match_type, team_a, team_b, match_id in zip(
        *(series[column] for column in columns)
    ):
        for track, group, rank in bracket_positions(match_type):
            rows.append((season, tournament, stage, track, group, rank, match_id, team_a, team_b))
    names = ["season", "Tournament", "Stage", "track", "group", "rank", "match_id", "a", "b"]
    return pd.DataFrame(rows, columns=names)


def bracket_order(series):
    """Match ID order against the order that bracket round names impose.

    `pairs` counts every two series of one bracket track in different rounds; `same_team`
    counts only pairs that share a team, which that team cannot have played out of order.
    """
    placed = placed_in_brackets(series)
    bracket = ["season", "Tournament", "Stage", "track", "group"]
    by_team = pd.concat(
        [
            placed.drop(columns="b").rename(columns={"a": "team"}),
            placed.drop(columns="a").rename(columns={"b": "team"}),
        ]
    )
    out = {}
    for label, frame, keys in (
        ("pairs", placed, bracket),
        ("same_team_pairs", by_team, bracket + ["team"]),
    ):
        for group_key, group in frame.groupby(keys, sort=True):
            if len(group) < 2:
                continue
            pairs, wrong = order_violations(group["rank"], group.match_id)
            season, track = str(group_key[0]), group_key[3]
            for cell in (
                out.setdefault(season, {}).setdefault("all_tracks", {}),
                out[season].setdefault("by_track", {}).setdefault(track, {}),
            ):
                cell[label] = cell.get(label, 0) + pairs
                wrong_label = f"{label}_in_the_wrong_id_order"
                cell[wrong_label] = cell.get(wrong_label, 0) + wrong
    is_placed = series["Match Type"].map(lambda name: bool(bracket_positions(name)))
    for season, count in is_placed.groupby(series.season).sum().items():
        out.setdefault(str(season), {})["series_placed_in_a_bracket"] = int(count)
        out[str(season)]["series"] = int((series.season == season).sum())
    return out


def stage_order(series):
    out = {}
    for (season, _), group in series.groupby(["season", "Tournament"], sort=True):
        for first, second in STAGE_ORDER:
            a = group.loc[group.Stage == first, "match_id"].to_numpy()
            b = group.loc[group.Stage == second, "match_id"].to_numpy()
            if not len(a) or not len(b):
                continue
            cell = out.setdefault(str(season), {}).setdefault(
                f"{first} before {second}",
                {"tournaments": 0, "tournaments_fully_in_order": 0, "pairs": 0, "wrong_pairs": 0},
            )
            cell["tournaments"] += 1
            cell["tournaments_fully_in_order"] += int(a.max() < b.min())
            cell["pairs"] += len(a) * len(b)
            cell["wrong_pairs"] += int((a[:, None] > b[None, :]).sum())
    return out


def named_before(first, second):
    """Rules under which tournament `first` ends before `second` starts, judged by name."""
    rules = []
    a, b = LEAGUE.match(first), LEAGUE.match(second)
    if a and b and a.group(1) == b.group(1) and LEAGUE_RANK[a.group(2)] < LEAGUE_RANK[b.group(2)]:
        rules.append("kickoff_then_stage_1_then_stage_2_in_a_region")
    a, b = CHALLENGERS.match(first), CHALLENGERS.match(second)
    if a and b and a.group(1) == b.group(1):
        stage_a, stage_b = int(a.group(2)), int(b.group(2))
        numbered = a.group(3) and b.group(3) and int(a.group(3)) < int(b.group(3))
        if stage_a < stage_b or (stage_a == stage_b and numbered):
            rules.append("challengers_in_stage_and_number_order_in_a_region")
    if CHAMPIONS.match(second) and not CHAMPIONS.match(first):
        rules.append("everything_before_champions")
    return rules


def tournament_order(series):
    out = {}
    for season, group in series.groupby("season", sort=True):
        ids = {name: part.match_id.to_numpy() for name, part in group.groupby("Tournament")}
        for first in sorted(ids):
            for second in sorted(ids):
                for rule in named_before(first, second):
                    a, b = ids[first], ids[second]
                    wrong = int((a[:, None] > b[None, :]).sum())
                    cell = out.setdefault(rule, {}).setdefault(
                        str(season),
                        {
                            "tournament_pairs": 0,
                            "tournament_pairs_with_id_ranges_in_order": 0,
                            "series_pairs": 0,
                            "series_pairs_in_the_wrong_id_order": 0,
                            "out_of_order": [],
                        },
                    )
                    cell["tournament_pairs"] += 1
                    cell["tournament_pairs_with_id_ranges_in_order"] += int(a.max() < b.min())
                    cell["series_pairs"] += len(a) * len(b)
                    cell["series_pairs_in_the_wrong_id_order"] += wrong
                    if wrong:
                        cell["out_of_order"].append(
                            f"{first} (ids {int(a.min())}-{int(a.max())}) before "
                            f"{second} (ids {int(b.min())}-{int(b.max())}): "
                            f"{int((b < a.max()).sum())} of {len(b)} later series have an ID "
                            "below the earlier tournament's highest"
                        )
    return out


def tournament_id_ranges(series, first_season=2023):
    out = {}
    recent = series[series.season >= first_season]
    for season, group in recent.groupby("season", sort=True):
        spans = group.groupby("Tournament").match_id.agg(["min", "max", "size"])
        out[str(season)] = [
            {
                "tournament": name,
                "series": int(row["size"]),
                "lowest_id": int(row["min"]),
                "highest_id": int(row["max"]),
            }
            for name, row in spans.sort_values(["min", "max"]).iterrows()
        ]
    return out


def dated_order(series, ids, games):
    """Match ID order against real dates, for the maps the current dataset also holds."""
    columns = ["Game ID", "Match ID", "season", "Tournament", "Stage", "Match Type"]
    linked = games[["GameID", "MatchID", "Date"]].merge(
        ids[columns], left_on=["GameID", "MatchID"], right_on=["Game ID", "Match ID"]
    )
    linked = linked.assign(game_id=number(linked["Game ID"]))
    by_folder = linked.groupby("season").Date.agg(["min", "max", "size"])
    played = linked.groupby("Match ID").agg(
        date=("Date", "min"),
        timestamps=("Date", "nunique"),
        tournament=("Tournament", "first"),
        stage=("Stage", "first"),
        match_type=("Match Type", "first"),
        lowest_game_id=("game_id", "min"),
    )
    played = played.reset_index()
    played["match_id"] = played["Match ID"].astype("int64")
    played["when"] = pd.to_datetime(played.date)
    played = played.sort_values("match_id").reset_index(drop=True)
    days = ((played.when - played.when.min()).dt.total_seconds() / 86400).to_numpy()
    match_id = played.match_id.to_numpy()
    tournament = played.tournament.to_numpy()

    lower_id = match_id[:, None] < match_id[None, :]
    comparable = lower_id & (days[:, None] != days[None, :])
    wrong = lower_id & (days[:, None] > days[None, :])
    same = tournament[:, None] == tournament[None, :]
    # Sorted by ID, the series at position i "should" have the i-th earliest date.
    off_by = np.abs(days - np.sort(days))
    out = {
        "maps_in_the_current_dataset": len(games),
        "maps_linked_by_game_id_and_match_id": len(linked),
        "linked_maps_by_season_folder": {
            str(season): {"maps": int(row["size"]), "first": row["min"], "last": row["max"]}
            for season, row in by_folder.iterrows()
        },
        "series": len(played),
        "series_whose_maps_share_one_timestamp": int((played.timestamps == 1).sum()),
        "rank_correlation_of_match_id_and_date": round(
            float(pd.Series(match_id).rank().corr(pd.Series(days).rank())), 4
        ),
        "rank_correlation_of_match_id_and_lowest_game_id": round(
            float(played.match_id.rank().corr(played.lowest_game_id.rank())), 4
        ),
        "series_pairs_with_different_dates": int(comparable.sum()),
        "pairs_where_the_lower_id_was_played_later": int(wrong.sum()),
        "percent_wrong": pct(int(wrong.sum()), int(comparable.sum())),
        "same_tournament_pairs": int((comparable & same).sum()),
        "same_tournament_pairs_wrong": int((wrong & same).sum()),
        "same_tournament_percent_wrong": pct(
            int((wrong & same).sum()), int((comparable & same).sum())
        ),
        "different_tournament_pairs": int((comparable & ~same).sum()),
        "different_tournament_pairs_wrong": int((wrong & ~same).sum()),
        "different_tournament_percent_wrong": pct(
            int((wrong & ~same).sum()), int((comparable & ~same).sum())
        ),
        "days_out_of_place_when_sorted_by_id": {
            "median": round(float(np.median(off_by)), 2),
            "p90": round(float(np.quantile(off_by, 0.9)), 2),
            "p99": round(float(np.quantile(off_by, 0.99)), 2),
            "max": round(float(off_by.max()), 2),
            "series_more_than_1_day_out": int((off_by > 1).sum()),
            "series_more_than_7_days_out": int((off_by > 7).sum()),
        },
    }

    # A split at an ID threshold: how many series land on the wrong side by date?
    date_rank = np.argsort(np.argsort(days, kind="stable"), kind="stable")
    position = np.arange(len(played))
    out["split_at_an_id_threshold"] = {}
    for share in (0.70, 0.85):
        cut = int(len(played) * share)
        boundary = np.sort(days)[cut]
        early = position < cut
        out["split_at_an_id_threshold"][f"first_{int(share * 100)}_percent"] = {
            "series_on_the_wrong_side_by_date": int((early != (date_rank < cut)).sum()),
            "early_series_played_after_the_boundary_date": int((early & (days > boundary)).sum()),
            "latest_such_series_days_after_the_boundary": round(
                float(np.clip(days[early] - boundary, 0, None).max()), 1
            ),
        }

    # Pairs of series that share a team: the order that matters for a team's history.
    teams = series.merge(played[["match_id", "when", "tournament"]], "inner", "match_id")
    teams = pd.concat([teams.rename(columns={column: "team"}) for column in ("Team A", "Team B")])[
        ["team", "match_id", "when", "tournament"]
    ]
    cell = {"pairs": 0, "wrong": 0, "same_tournament_pairs": 0, "same_tournament_wrong": 0}
    consecutive = consecutive_wrong = 0
    for _, group in teams.sort_values(["team", "match_id"]).groupby("team", sort=True):
        identifier = group.match_id.to_numpy()
        when = group.when.to_numpy().astype("datetime64[s]").astype(np.int64)
        event = group.tournament.to_numpy()
        lower = identifier[:, None] < identifier[None, :]
        differ = lower & (when[:, None] != when[None, :])
        late = lower & (when[:, None] > when[None, :])
        together = event[:, None] == event[None, :]
        cell["pairs"] += int(differ.sum())
        cell["wrong"] += int(late.sum())
        cell["same_tournament_pairs"] += int((differ & together).sum())
        cell["same_tournament_wrong"] += int((late & together).sum())
        consecutive += len(group) - 1
        consecutive_wrong += int((np.diff(when) < 0).sum())
    cell["percent_wrong"] = pct(cell["wrong"], cell["pairs"])
    cell["same_tournament_percent_wrong"] = pct(
        cell["same_tournament_wrong"], cell["same_tournament_pairs"]
    )
    cell["consecutive_series_of_a_team_by_id"] = consecutive
    cell["of_those_played_in_the_other_order"] = consecutive_wrong
    out["series_sharing_a_team"] = cell

    # Whole tournaments whose date ranges do not overlap.
    spans = played.groupby("tournament").agg(
        start=("when", "min"),
        end=("when", "max"),
        low=("match_id", "min"),
        high=("match_id", "max"),
    )
    spans = spans.reset_index()
    pairs = spans.merge(spans, how="cross", suffixes=("_a", "_b"))
    pairs = pairs[pairs.end_a < pairs.start_b]
    out["tournaments"] = len(spans)
    out["tournament_pairs_where_one_ended_before_the_other_began"] = len(pairs)
    out["of_those_with_id_ranges_apart_and_in_order"] = int((pairs.high_a < pairs.low_b).sum())
    out["of_those_with_lowest_ids_in_order"] = int((pairs.low_a < pairs.low_b).sum())

    # Is the bracket order itself right? Compare it with real dates, then with IDs.
    renamed = played.rename(
        columns={"tournament": "Tournament", "stage": "Stage", "match_type": "Match Type"}
    )
    placed = placed_in_brackets(renamed.assign(**{"season": 0, "Team A": "", "Team B": ""}))
    placed = placed.merge(played[["match_id", "when"]], "inner", "match_id")
    oracle = {"pairs": 0, "wrong_by_date": 0, "wrong_by_id": 0}
    for _, group in placed.groupby(["Tournament", "Stage", "track", "group"], sort=True):
        when = group.when.to_numpy().astype("datetime64[s]").astype(np.int64)
        pairs_here, by_date = order_violations(group["rank"], when)
        oracle["pairs"] += pairs_here
        oracle["wrong_by_date"] += by_date
        oracle["wrong_by_id"] += order_violations(group["rank"], group.match_id)[1]
    out["bracket_order_against_dates"] = oracle
    return out


# Question 4: economy.


def economy_rows(season, t, good):
    """Economy rows of the maps whose economy file agrees with the rebuilt rounds."""
    teams = t["maps"].loc[t["maps"].usable, KEY + ["Team A", "Team B"]]
    eco = t["eco_rounds"].merge(good[KEY], "inner", KEY).merge(teams, "inner", KEY)
    return eco.assign(
        season=season,
        round=number(eco["Round Number"]),
        loadout=parse_credits(eco["Loadout Value"]).to_numpy(),
        remaining=parse_credits(eco["Remaining Credits"]).to_numpy(),
    )


def economy_values(eco):
    """Do the economy columns look like buy-phase values? One development season."""
    opening = eco["round"].isin([1, 13])
    pistol = eco.Type == "Pistol"
    plain = eco[~pistol]
    kinds = plain.groupby("loadout").Type.nunique()
    bands = plain.groupby("Type").loadout.agg(["min", "max", "size"])
    first = eco[eco["round"] == 1]
    start = first.loadout + first.remaining
    return {
        "rows": len(eco),
        "unparsed_loadout_values": int(eco.loadout.isna().sum()),
        "unparsed_remaining_credits": int(eco.remaining.isna().sum()),
        "loadout_values_not_a_multiple_of_100": int((eco.loadout % 100 != 0).sum()),
        "types": tally(eco.Type),
        "rows_typed_pistol": int(pistol.sum()),
        "rows_on_round_1_or_13": int(opening.sum()),
        "rows_typed_pistol_on_round_1_or_13": int((pistol & opening).sum()),
        "types_on_round_1_or_13": tally(eco[opening].Type),
        "loadout_range_by_type": {
            str(name): {
                "min": float(row["min"]),
                "max": float(row["max"]),
                "rows": int(row["size"]),
            }
            for name, row in bands.iterrows()
        },
        "loadout_values_given_more_than_one_type": sorted(float(v) for v in kinds[kinds > 1].index),
        "round_1": {
            "rows": len(first),
            "loadout_median": float(first.loadout.median()),
            "loadout_max": float(first.loadout.max()),
            "remaining_median": float(first.remaining.median()),
            "remaining_p99": float(first.remaining.quantile(0.99)),
            "loadout_plus_remaining_p01": float(start.quantile(0.01)),
            "loadout_plus_remaining_median": float(start.median()),
            "loadout_plus_remaining_p99": float(start.quantile(0.99)),
            "rows_with_loadout_plus_remaining_from_3500_to_4600": int(
                start.between(3500, 4600).sum()
            ),
        },
    }


def economy_timing(eco):
    """Does a team's buy relate more to the round before it than to the round after it?

    For each round the difference between the teams (Team A minus Team B) in loadout value
    and in remaining credits is scored, as an AUC, against Team A winning the previous round,
    that round, and the next round. A value recorded in the buy phase must follow the previous
    round, whose result decides the money. Rounds 1 and 13 start from a reset, so there a
    buy-phase value can say almost nothing about the winner, while a value recorded after the
    round (survivors keep their weapons) would.
    """
    index = KEY + ["round"]
    a = eco[eco.Team == eco["Team A"]].set_index(index)
    b = eco[eco.Team == eco["Team B"]].set_index(index)
    wide = a[["loadout", "remaining", "Outcome"]].join(
        b[["loadout", "remaining"]], how="inner", rsuffix="_b"
    )
    wide = wide.reset_index().sort_values(index)
    wide["loadout_difference"] = wide.loadout - wide.loadout_b
    wide["remaining_difference"] = wide.remaining - wide.remaining_b
    wide["won"] = (wide.Outcome == "Win").astype(float)
    by_map = wide.groupby(KEY, sort=False)
    wide["won_previous"] = by_map.won.shift(1)
    wide["won_next"] = by_map.won.shift(-1)
    reset = wide["round"].isin([1, 13])
    out = {"rounds": len(wide), "rounds_scored": int((~reset).sum())}
    for feature in ("loadout_difference", "remaining_difference"):
        for target in ("won_previous", "won", "won_next"):
            rows = wide.loc[~reset, [feature, target]].dropna()
            auc = roc_auc_score(rows[target], rows[feature])
            out[f"auc_of_{feature}_for_team_a_{target}"] = round(float(auc), 4)
    opening = wide[reset].dropna(subset=["loadout_difference"])
    out["rounds_1_and_13"] = len(opening)
    out["auc_of_loadout_difference_for_team_a_won_on_rounds_1_and_13"] = round(
        float(roc_auc_score(opening.won, opening.loadout_difference)), 4
    )
    return out


# Question 5: identity.


def name_collisions(frame, name, identifier):
    pairs = frame[[name, identifier]].drop_duplicates()
    with_id = pairs[pairs[identifier] != ""]
    per_name = with_id.groupby(name)[identifier].nunique()
    per_id = with_id.groupby(identifier)[name].nunique()
    folded = pairs[name].str.casefold().str.replace(r"\s+", " ", regex=True).str.strip()
    variants = pairs.assign(folded=folded).groupby("folded")[name].nunique()
    return {
        "distinct_names": int(pairs[name].nunique()),
        "distinct_ids": int(with_id[identifier].nunique()),
        "names_without_an_id": int(pairs.loc[pairs[identifier] == "", name].nunique()),
        "names_with_more_than_one_id": int((per_name > 1).sum()),
        "ids_with_more_than_one_name": int((per_id > 1).sum()),
        "name_groups_differing_only_by_case_or_spacing": int((variants > 1).sum()),
    }


def title_names(t):
    """Team names in the match title ('A vs B') against the Team A and Team B columns.

    Returns the counts, the names found in titles, and the column names that stand in for a
    different title name.
    """
    usable = t["maps"][t["maps"].usable]
    parts = usable["Match Name"].str.split(" vs ", regex=False)
    clean = parts.str.len() == 2
    left, right = parts.str[0].str.strip(), parts.str[1].str.strip()
    a_differs = clean & (left != usable["Team A"])
    b_differs = clean & (right != usable["Team B"])
    stand_ins = pd.concat([usable.loc[a_differs, "Team A"], usable.loc[b_differs, "Team B"]])
    titles = pd.concat([left[a_differs], right[b_differs]])
    counts = {
        "usable_maps": len(usable),
        "maps_whose_title_holds_exactly_two_names": int(clean.sum()),
        "maps_where_a_team_column_differs_from_the_title": int((a_differs | b_differs).sum()),
        "title_name_and_the_column_name_used_instead": tally(titles + " -> " + stand_ins),
    }
    return counts, set(left[clean]) | set(right[clean]), set(stand_ins)


def identity(root, small, boards):
    """`small` holds, per season, the ID files and the team columns of every match file."""
    years = sorted(small)
    players = pd.concat([small[year]["players_ids"].assign(season=year) for year in years])
    teams = pd.concat([small[year]["teams_ids"].assign(season=year) for year in years])
    mapping = pd.read_csv(
        Path(root) / "all_ids/all_teams_mapping.csv", dtype=str, keep_default_na=False
    )
    out = {
        "players_all_seasons": name_collisions(players, "Player", "Player ID"),
        "players_2023_onward": name_collisions(
            players[players.season >= 2023], "Player", "Player ID"
        ),
        "teams_all_seasons": name_collisions(teams, "Team", "Team ID"),
        "teams_2023_onward": name_collisions(teams[teams.season >= 2023], "Team", "Team ID"),
        "by_season": {},
    }
    every_team = set()
    for year in years:
        t, board = small[year], boards[year]
        ids, team_ids = t["players_ids"], t["teams_ids"]
        known = set(t["maps"]["Team A"]) | set(t["maps"]["Team B"])
        every_team |= set(board.Team)
        stray = {}
        for name in (*DETAIL_FILES, "draft_phase"):
            if t[name] is not None:
                values = set().union(*(set(t[name][column]) for column in t[name].columns))
                stray[name] = len(values - known)
        per_player = board.groupby("Player").Team.nunique()
        out["by_season"][str(year)] = {
            "player_id_rows": len(ids),
            "distinct_player_names_in_the_id_file": int(ids.Player.nunique()),
            "player_names_without_an_id": int((ids["Player ID"] == "").sum()),
            "scoreboard_player_names": int(board.Player.nunique()),
            "scoreboard_player_names_absent_from_the_id_file": int(
                (~board.Player.drop_duplicates().isin(set(ids.Player))).sum()
            ),
            "scoreboard_player_names_on_more_than_one_team": int((per_player > 1).sum()),
            "team_id_rows": len(team_ids),
            "distinct_team_names_in_the_id_file": int(team_ids.Team.nunique()),
            "scoreboard_team_names": int(board.Team.nunique()),
            "scoreboard_team_names_absent_from_the_id_file": sorted(
                set(board.Team) - set(team_ids.Team)
            ),
            "team_values_that_are_not_a_full_team_name_by_file": stray,
            "match_titles": t["titles"][0],
        }
    title_teams = set().union(*(small[year]["titles"][1] for year in years))
    stand_ins = set().union(*(small[year]["titles"][2] for year in years))
    out["column_names_used_instead_of_a_title_name"] = sorted(stand_ins)
    out["of_those_also_a_title_name_in_some_season"] = sorted(stand_ins & title_teams)
    out["all_teams_mapping"] = {
        "rows": len(mapping),
        "distinct_abbreviations": int(mapping.Abbreviated.nunique()),
        "abbreviations_with_more_than_one_full_name": int(
            (mapping.groupby("Abbreviated")["Full Name"].nunique() > 1).sum()
        ),
        "distinct_full_names": int(mapping["Full Name"].nunique()),
        "scoreboard_team_names": len(every_team),
        "scoreboard_team_names_with_an_abbreviation": len(every_team & set(mapping["Full Name"])),
    }
    return out


# Question 6: coverage.


def coverage(season, t, joined, parts, board, summary):
    usable = t["maps"][t["maps"].usable]
    sided, economy, kills = parts["sided"], parts["economy"], t["rounds_kills"]
    kill_maps = kills[KEY].drop_duplicates().merge(usable[KEY], "inner", KEY)
    out = {
        "tournaments": int(usable.Tournament.nunique()),
        "series": len(usable[MATCH_KEY].drop_duplicates()),
        "maps": len(usable),
        "rounds": int(usable.total_rounds.sum()),
        "distinct_player_names": int(board.Player.nunique()),
        "distinct_team_names": len(set(usable["Team A"]) | set(usable["Team B"])),
        "maps_in_stages_named_qualifier": int(
            usable.Stage.str.contains("Qualifier", case=False).sum()
        ),
        "maps_with_a_game_id": len(joined),
        "maps_with_rounds_and_sides": len(sided),
        "rounds_with_sides": int(sided.total_rounds.sum()),
        "maps_with_economy": len(economy),
        "rounds_with_economy": int(economy.economy_rounds.sum()),
        "maps_with_ten_player_scoreboard": int(summary.ten_players.sum()),
        "maps_with_scoreboard_basics": int(summary.basics_ok.sum()),
        "maps_with_every_player_model_input": int(summary.full_ok.sum()),
        "scoreboard_rows": len(board),
        "scoreboard_rows_missing": {
            column: int((board[column] == "").sum()) for column in STAT_COLUMNS
        },
        "round_kill_rows": len(kills),
        "round_kill_rows_by_type": tally(kills["Kill Type"]),
        "maps_with_round_kill_rows": len(kill_maps),
        "multi_kill_rows_2k_to_5k": int(kills["Kill Type"].isin(["2k", "3k", "4k", "5k"]).sum()),
        "kills_on_the_scoreboards_of_those_maps": int(
            number(board.merge(kill_maps, "inner", KEY).Kills).sum()
        ),
    }
    per_tournament = usable.groupby("Tournament").size().rename("maps").to_frame()
    columns = {
        "with_rounds_and_sides": sided[KEY],
        "with_economy": economy[KEY],
        "with_every_player_model_input": summary.loc[summary.full_ok, KEY],
    }
    if t["player_loadouts"] is not None:
        loadouts = t["player_loadouts"][KEY].drop_duplicates().merge(usable[KEY], "inner", KEY)
        out["maps_with_loadouts"] = len(loadouts)
        columns["with_loadouts"] = loadouts
    for name, keys in columns.items():
        per_tournament[name] = keys.groupby("Tournament").size()
    per_tournament = per_tournament.fillna(0).astype(int)
    without = per_tournament[per_tournament.with_economy == 0]
    out["tournaments_with_no_economy"] = len(without)
    out["maps_in_tournaments_with_no_economy"] = int(without.maps.sum())
    if season >= 2023:
        out["by_tournament"] = {
            name: {column: int(value) for column, value in row.items()}
            for name, row in per_tournament.iterrows()
        }
    else:
        # Economy data begins partway through 2021: show where, in match ID order.
        ordered = joined.assign(match_id=number(joined["Match ID"])).sort_values("match_id")
        ordered = ordered.merge(economy[KEY].assign(economy=1), "left", KEY)
        tenth = np.minimum(np.arange(len(ordered)) * 10 // len(ordered), 9)
        out["economy_by_tenth_of_match_id_order"] = [
            {
                "lowest_match_id": int(part.match_id.min()),
                "highest_match_id": int(part.match_id.max()),
                "maps": len(part),
                "with_economy": int(part.economy.notna().sum()),
            }
            for _, part in ordered.groupby(tenth)
        ]
    return out


def play_summary(parts):
    """How rounds and maps went, for a season whose outcomes may be studied."""
    sided = parts["sided"]
    rounds = parts["methods"].merge(sided[KEY + ["Team A", "first_side_a"]], "inner", KEY)
    a_attacks = round_side(rounds.first_side_a, rounds["round"]).to_numpy() == "attack"
    a_won = (rounds.winner == rounds["Team A"]).to_numpy()
    margin = (sided.a_score - sided.b_score).abs()
    return {
        "rounds": len(rounds),
        "rounds_won_by_the_attacking_side": int((a_attacks == a_won).sum()),
        "percent_won_by_the_attacking_side": pct(int((a_attacks == a_won).sum()), len(rounds)),
        "rounds_by_win_method": tally(rounds.method),
        "maps": len(sided),
        "maps_that_went_to_overtime": int((sided.total_rounds > REGULATION_ROUNDS).sum()),
        "maps_won_by_eight_rounds_or_more": int((margin >= 8).sum()),
        "mean_round_margin": round(float(margin.mean()), 2),
    }


# Question 7: the same games in the dataset the app uses today.


def current_column(frame, name):
    """A column of the current dataset after a merge that may have suffixed it."""
    return frame[f"{name}_current"] if f"{name}_current" in frame else frame[name]


def compare_current(t, joined, parts, board, current):
    """Counts of agreement for the maps that both datasets hold, by VLR game and match ID."""
    games, old_rounds, old_players = current
    linked = games.merge(
        joined,
        left_on=["GameID", "MatchID"],
        right_on=["Game ID", "Match ID"],
        suffixes=("_current", ""),
    )
    if linked.empty:
        return {}
    team_id = dict(zip(t["teams_ids"].Team, t["teams_ids"]["Team ID"]))
    player_id = dict(zip(t["players_ids"].Player, t["players_ids"]["Player ID"]))
    a_id, b_id = linked["Team A"].map(team_id), linked["Team B"].map(team_id)
    same_score = (number(linked.Team1_Rounds) == linked.a_score) & (
        number(linked.Team2_Rounds) == linked.b_score
    )
    out = {
        "maps": {
            "linked": len(linked),
            "same_map_name": int(
                (linked.Map_current.str.casefold() == linked.Map.str.casefold()).sum()
            ),
            "current_team_1_has_team_a_name": int((linked.Team1 == linked["Team A"]).sum()),
            "current_team_1_has_team_b_name": int((linked.Team1 == linked["Team B"]).sum()),
            "team_ids_match_in_the_same_order": int(
                ((linked.Team1ID == a_id) & (linked.Team2ID == b_id)).sum()
            ),
            "team_ids_match_in_the_other_order": int(
                ((linked.Team1ID == b_id) & (linked.Team2ID == a_id)).sum()
            ),
            "same_score_taking_team_1_as_team_a": int(same_score.sum()),
        }
    }
    game_of = linked[KEY + ["GameID"]]

    # Rounds: winner, win type and side, taking current Team1 as Team A.
    new = parts["methods"].merge(parts["sided"][KEY + ["Team A", "first_side_a"]], "inner", KEY)
    new = new.merge(game_of, "inner", KEY)
    new["a_won"] = (new.winner == new["Team A"]).astype(float)
    new["a_side"] = round_side(new.first_side_a, new["round"]).to_numpy()
    old = old_rounds.drop(columns=["Map", "Date"]).assign(round=number(old_rounds.RoundNumber))
    both = new.merge(old, "inner", ["GameID", "round"])
    same_winner = both.a_won == number(both.Team1_RoundWon)
    side_known = both.Team1_Side != ""
    out["rounds"] = {
        "compared": len(both),
        "same_winner": int(same_winner.sum()),
        "maps_compared": int(both.GameID.nunique()),
        "maps_with_every_winner_the_same": int(same_winner.groupby(both.GameID).all().sum()),
        "win_type_pairs": tally(both.method + " = " + both.WinType_POST_ROUND),
        "rounds_with_a_side_in_the_current_data": int(side_known.sum()),
        "of_those_with_the_same_side": int((side_known & (both.a_side == both.Team1_Side)).sum()),
        "rounds_without_a_side_in_the_current_data": int((~side_known).sum()),
        "of_those_in_overtime": int((~side_known & (both["round"] > REGULATION_ROUNDS)).sum()),
    }

    # Economy: the current data's "bank" and buy type against the new columns.
    eco = economy_rows(0, t, parts["economy"]).merge(game_of, "inner", KEY)
    eco = eco[eco.Team == eco["Team A"]].merge(old, "inner", ["GameID", "round"])
    bank = number(eco.Team1Bank_ObservedTimingUnknown)
    out["economy"] = {
        "team_rounds_compared": len(eco),
        "bank_equals_remaining_credits": int((bank == eco.remaining).sum()),
        "bank_within_100_of_remaining_credits": int(((bank - eco.remaining).abs() <= 100).sum()),
        "bank_equals_loadout_value": int((bank == eco.loadout).sum()),
        "type_pairs": tally(eco.Type + " = " + eco.Team1BuyType_ObservedTimingUnknown),
    }
    months = linked.assign(month=linked.Date.str[:7]).merge(
        parts["economy"][KEY].assign(economy=1), "left", KEY
    )
    out["linked_maps_by_month"] = {
        month: {"maps": len(part), "with_economy": int(part.economy.notna().sum())}
        for month, part in months.groupby("month")
    }

    # Players: the same person, by VLR player ID, with the same statistics.
    rows = board.merge(game_of, "inner", KEY)
    rows = rows.assign(PlayerID=rows.Player.map(player_id))
    matched = rows.merge(old_players, "inner", ["GameID", "PlayerID"], suffixes=("", "_current"))
    out["players"] = {
        "current_rows_in_linked_maps": int(old_players.GameID.isin(set(linked.GameID)).sum()),
        "new_rows_in_linked_maps": len(rows),
        "new_rows_whose_name_has_no_player_id": int((rows.PlayerID == "").sum()),
        "rows_matched_on_game_id_and_player_id": len(matched),
        "same_agent": int((matched.Agents.str.casefold() == matched.Agent.str.casefold()).sum()),
    }
    for new_name, old_name, scale in CURRENT_STATS:
        ours = number(matched[new_name].str.replace("%", "", regex=False))
        theirs = number(current_column(matched, old_name)) * scale
        present = ours.notna() & theirs.notna()
        gap = (ours - theirs).abs()
        out["players"][f"{old_name}_both_present"] = int(present.sum())
        out["players"][f"{old_name}_within_half_a_unit"] = int((present & (gap <= 0.5)).sum())
        out["players"][f"{old_name}_within_two_units"] = int((present & (gap <= 2)).sum())
    extra = t["kills_stats"][t["kills_stats"].Map != ALL_MAPS].merge(game_of, "inner", KEY)
    extra = extra.assign(PlayerID=extra.Player.map(player_id))
    extra = extra.merge(old_players, "inner", ["GameID", "PlayerID"], suffixes=("", "_current"))
    out["kill_stats"] = {"rows_matched": len(extra)}
    for new_name, old_name in CURRENT_KILL_STATS:
        # An empty cell in kills_stats.csv means zero.
        ours = number(extra[new_name]).fillna(0)
        theirs = number(current_column(extra, old_name)).fillna(0)
        out["kill_stats"][f"{old_name}_equal"] = int((ours == theirs).sum())
    return out


def proposed_split(by_season, boards):
    """Row counts for the proposed season split, and how many names carry over."""
    parts = {**PROPOSED_SPLIT, "train_on_2023_and_2024_only": (2023, 2024)}
    out = {}
    for part, part_seasons in parts.items():
        rows = [by_season[str(season)] for season in part_seasons]
        out[part] = {
            "seasons": list(part_seasons),
            "series": sum(row["series"] for row in rows),
            "maps": sum(row["maps"] for row in rows),
            "round_rows": sum(row["rounds_with_sides"] for row in rows),
            "round_rows_with_economy": sum(row["rounds_with_economy"] for row in rows),
            "player_rows": 10 * sum(row["maps_with_scoreboard_basics"] for row in rows),
            "player_rows_with_every_model_input": 10
            * sum(row["maps_with_every_player_model_input"] for row in rows),
        }
    players = {season: set(board.Player) for season, board in boards.items()}
    teams = {season: set(board.Team) for season, board in boards.items()}
    train = PROPOSED_SPLIT["train"]
    out["names_seen_in_training_seasons"] = {
        str(season): {
            "player_names": len(players[season]),
            "of_those_seen_in_2021_to_2024": len(
                players[season] & set().union(*(players[year] for year in train))
            ),
            "of_those_seen_in_2023_or_2024": len(players[season] & (players[2023] | players[2024])),
            "team_names": len(teams[season]),
            "team_names_seen_in_2021_to_2024": len(
                teams[season] & set().union(*(teams[year] for year in train))
            ),
        }
        for season in (*PROPOSED_SPLIT["validation"], *PROPOSED_SPLIT["test"])
    }
    return out


def names_carried_over(boards):
    """How many of each recent season's names already appear in 2021 or 2022."""
    early_players = set(boards[2021].Player) | set(boards[2022].Player)
    early_teams = set(boards[2021].Team) | set(boards[2022].Team)
    return {
        str(season): {
            "player_names": int(board.Player.nunique()),
            "of_those_seen_in_2021_or_2022": len(set(board.Player) & early_players),
            "team_names": int(board.Team.nunique()),
            "team_names_seen_in_2021_or_2022": len(set(board.Team) & early_teams),
        }
        for season, board in boards.items()
        if season >= 2023
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dataset", type=Path, help="directory holding vct_2021 ... and all_ids")
    parser.add_argument(
        "--current",
        type=Path,
        help="directory of the current dataset (games_joined.csv, rounds_normalized.csv, "
        "players_joined.csv), whose dated games overlap the 2021 season",
    )
    parser.add_argument("--output", type=Path, default=Path("docs/data-audit-vct.json"))
    args = parser.parse_args()

    root = args.dataset
    years = seasons(root)
    all_ids = pd.read_csv(
        root / "all_ids/all_matches_games_ids.csv", dtype=str, keep_default_na=False
    )
    current = None
    if args.current:
        current = tuple(
            pd.read_csv(args.current / name, dtype=str, keep_default_na=False)
            for name in ("games_joined.csv", "rounds_normalized.csv", "players_joined.csv")
        )

    q1, q2, q4, q6, q7, map_order = {}, {}, {}, {}, {}, {}
    small, boards, series, ids, economy = {}, {}, [], [], []
    for season in years:
        t = load_season(root, season)
        board = scoreboard_rows(t)
        q1[str(season)], joined = keys_and_joins(season, t, all_ids)
        q2[str(season)], parts = rounds_and_sides(t)
        summary = scoreboard_summary(t["overview"], t["kills_stats"], t["maps"])
        q6[str(season)] = coverage(season, t, joined, parts, board, summary)
        map_order[str(season)] = map_order_in_series(t, joined)
        if season in DEVELOPMENT_SEASONS:
            rows = economy_rows(season, t, parts["economy"])
            q4[str(season)] = economy_values(rows)
            q6[str(season)]["play"] = play_summary(parts)
            economy.append(rows)
        if current:
            add_counts(q7, compare_current(t, joined, parts, board, current))
        series.append(season_series(season, t))
        ids.append(t["ids"].assign(season=season))
        boards[season] = board[["Player", "Team"]].drop_duplicates()
        # Keep only what the identity checks need, so each season's large tables are freed.
        small[season] = {
            name: None if t[name] is None else t[name].filter(regex="Team$").drop_duplicates()
            for name in (*DETAIL_FILES, "draft_phase")
        }
        small[season].update(
            maps=t["maps"][["Team A", "Team B"]],
            players_ids=t["players_ids"],
            teams_ids=t["teams_ids"],
            titles=title_names(t),
        )
        print(f"season {season} audited", flush=True)

    series = pd.concat(series, ignore_index=True)
    economy = pd.concat(economy, ignore_index=True)
    q3 = {
        "series_with_a_match_id": len(series),
        "season_boundaries": season_boundaries(series),
        "bracket_rounds": bracket_order(series),
        "stages_of_a_tournament": stage_order(series),
        "tournaments_ordered_by_name": tournament_order(series),
        "tournament_id_ranges": tournament_id_ranges(series),
        "map_order_within_a_series": map_order,
    }
    if current:
        q3["against_real_dates"] = dated_order(
            series, pd.concat(ids, ignore_index=True), current[0]
        )
    q4["timing"] = {
        "seasons_2021_to_2024": economy_timing(economy),
        "seasons_2021_to_2022": economy_timing(economy[economy.season <= 2022]),
        "seasons_2023_to_2024": economy_timing(economy[economy.season >= 2023]),
    }
    report = {
        "dataset": {
            "name": "Valorant Champion Tour 2021-2026 Data (Kaggle, ryanluong1)",
            "source": "scraped from VLR.gg",
            "seasons": years,
            "csv_files": sum(1 for _ in root.rglob("*.csv")),
            "seasons_whose_round_outcomes_were_studied": list(DEVELOPMENT_SEASONS),
        },
        "q1_keys_and_joins": q1,
        "q2_rounds_and_sides": q2,
        "q3_time_order": q3,
        "q4_economy": q4,
        "q5_identity": identity(root, small, boards),
        "q6_coverage": {"by_season": q6, "names_carried_over": names_carried_over(boards)},
        "q7_same_games_in_the_current_dataset": q7,
        "q8_proposed_split": proposed_split(q6, boards),
    }
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
