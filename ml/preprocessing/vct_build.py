"""Build the normalized tables the app imports from the VCT 2021-2026 dataset.

build(root) reads every season directory and returns eight tables and a quality report.
write() saves them as CSV with the report beside them. load() reads them back and refuses
files that do not match the report.

A map is kept only if it passes every check in EXCLUSIONS. A map that fails is left out and
counted once per season, under the first check it failed. Nothing is repaired or filled in:
a value the source does not have stays empty, and economy is never set to zero.

docs/data-audit-vct.md explains the rules used here: sides come from how rounds were won, team
names from the match title, IDs from each season's own ID files.
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ml.preprocessing.vct import (
    ALL_MAPS,
    KEY,
    MATCH_KEY,
    METHOD_WINNER_SIDE,
    OTHER_SIDE,
    REGULATION_ROUNDS,
    TABLES,
    clean_maps,
    economy_coverage,
    first_side_by_method,
    parse_credits,
    read_table,
    round_side,
    round_winners,
    seasons,
    summarize_rounds,
)
from ml.preprocessing.vct_order import order_series, read_stage, read_tournament

SOURCE_TABLES = (
    "maps_scores",
    "win_loss_rounds",
    "eco_rounds",
    "overview",
    "kills_stats",
    "ids",
    "players_ids",
    "teams_ids",
)

# Checks a map must pass, in the order they are applied.
EXCLUSIONS = (
    "no_map_name",
    "showmatch",
    "key_occurs_more_than_once",
    "no_single_game_id",
    "score_is_not_a_finished_map",
    "no_round_rows",
    "rounds_do_not_rebuild_the_score",
    "unknown_win_method",
    "no_round_tells_the_sides",
    "rounds_disagree_about_the_sides",
    "no_scoreboard",
    "scoreboard_is_not_ten_players_five_a_side",
    "player_without_one_agent",
    "player_without_kills_deaths_or_assists",
    "title_does_not_name_the_two_teams",
    "two_names_share_a_player_id",
)

# The app's codes for how a round was won.
WIN_TYPES = {
    "Elimination": "elim",
    "Detonated": "boom",
    "Defused": "defuse",
    "Time Expiry (No Plant)": "time",
}
# Lowest loadout value of each buy class. The dataset's own `Type` uses these bands in 2021 and
# 2022 and other bands from 2023, so the class is recomputed for every season.
BUY_CLASSES = ((20_000, "full-buy"), (10_000, "semi-buy"), (5_000, "semi-eco"), (0, "eco"))
FILE_BUY_TYPES = {
    "Eco: 0-5k": "eco",
    "Semi-eco: 5-10k": "semi-eco",
    "Semi-buy: 10-20k": "semi-buy",
    "Full buy: 20k+": "full-buy",
}
# Seasons after the last training season are held out: one to choose with, one to test on.
LAST_TRAINING_SEASON = 2024
# IDs for names the season's ID file does not cover start here, above every VLR ID.
GENERATED_ID_BASE = 1_000_000_000

# Whole-number columns of the scoreboard (overview.csv). A map needs the REQUIRED ones for all
# ten players; the others are empty for whole maps, mostly in the China league.
SCOREBOARD_COUNTS = {
    "ACS": "Average Combat Score",
    "Kills": "Kills",
    "Deaths": "Deaths",
    "Assists": "Assists",
    "PlusMinus": "Kills - Deaths (KD)",
    "ADR": "Average Damage Per Round",
    "FirstKills": "First Kills",
    "FirstDeaths": "First Deaths",
    "FKFD_PlusMinus": "Kills - Deaths (FKD)",
}
REQUIRED = ["Kills", "Deaths", "Assists"]
DETAIL = ["ACS", "ADR", "FirstKills", "FirstDeaths"]
# Columns of kills_stats.csv. An empty multi-kill or clutch cell means none.
COUNTED_WHEN_ROW_EXISTS = {
    "2k": "Num_2Ks",
    "3k": "Num_3Ks",
    "4k": "Num_4Ks",
    "5k": "Num_5Ks",
    "1v1": "OnevOne",
    "1v2": "OnevTwo",
    "1v3": "OnevThree",
    "1v4": "OnevFour",
    "1v5": "OnevFive",
}
STATED_WHEN_ROW_EXISTS = {"Econ": "Econ", "Spike Plants": "Plants", "Spike Defuses": "Defuses"}

# Every output table: column -> "int", "float" or "text". Also the column order of the files.
COLUMNS = {
    "tournaments": {"TournamentID": "int", "Season": "int", "Tournament": "text"},
    "stages": {
        "StageID": "int",
        "TournamentID": "int",
        "Stage": "text",
        "SourceStageID": "int",
    },
    "matches": {
        "MatchID": "int",
        "Season": "int",
        "Split": "text",
        "TournamentID": "int",
        "StageID": "int",
        "MatchType": "text",
        "Sequence": "int",
    },
    "teams": {"TeamID": "int", "Team": "text", "SourceTeamID": "int"},
    "players": {"PlayerID": "int", "PlayerName": "text", "SourcePlayerID": "int"},
    "games": {
        "GameID": "int",
        "MatchID": "int",
        "MapNumber": "int",
        "Sequence": "int",
        "Map": "text",
        "Team1ID": "int",
        "Team2ID": "int",
        "Team1": "text",
        "Team2": "text",
        "Team1_FirstSide": "text",
        "Team2_FirstSide": "text",
        "Team1_Rounds": "int",
        "Team2_Rounds": "int",
        "NumRounds": "int",
        "GameWinnerSide": "int",
    },
    "game_players": {
        "GameID": "int",
        "PlayerID": "int",
        "PlayerName": "text",
        "TeamSide": "int",
        "Agent": "text",
        "TeamWon": "int",
        "ACS": "int",
        "Kills": "int",
        "Deaths": "int",
        "Assists": "int",
        "PlusMinus": "int",
        "KAST_Percent": "float",
        "ADR": "int",
        "HS_Percent": "float",
        "FirstKills": "int",
        "FirstDeaths": "int",
        "FKFD_PlusMinus": "int",
        "Rating": "float",
        **dict.fromkeys(COUNTED_WHEN_ROW_EXISTS.values(), "int"),
        **dict.fromkeys(STATED_WHEN_ROW_EXISTS.values(), "int"),
    },
    "rounds": {
        "GameID": "int",
        "RoundNumber": "int",
        "Team1_PreScore": "int",
        "Team2_PreScore": "int",
        "Team1_Side": "text",
        "Team1_RoundWon": "int",
        "WinType_POST_ROUND": "text",
        "Team1_LoadoutValue": "int",
        "Team2_LoadoutValue": "int",
        "Team1_RemainingCredits": "int",
        "Team2_RemainingCredits": "int",
        "Team1_BuyClass": "text",
        "Team2_BuyClass": "text",
    },
}
ECONOMY_COLUMNS = [
    "Team1_LoadoutValue",
    "Team2_LoadoutValue",
    "Team1_RemainingCredits",
    "Team2_RemainingCredits",
    "Team1_BuyClass",
    "Team2_BuyClass",
]
DTYPES = {"int": "Int64", "float": "float64", "text": "object"}
REPORT_NAME = "quality_report.json"


def whole(values):
    """Text as whole numbers. Anything else, such as '' or '1.5', is missing."""
    number = pd.to_numeric(pd.Series(values, dtype="string").str.strip(), errors="coerce")
    number = number.astype("float64")
    return number.where(number == number.round()).astype("Int64")


def fraction(values):
    """Text such as '78%' as 0.78. Anything else is missing."""
    text = pd.Series(values, dtype="string").str.strip()
    percent = pd.to_numeric(text.str.removesuffix("%"), errors="coerce").astype("float64")
    return (percent / 100).where(text.str.endswith("%").fillna(False).astype(bool))


def decimal(values):
    """Text as a number. Anything else is missing."""
    text = pd.Series(values, dtype="string").str.strip()
    return pd.to_numeric(text, errors="coerce").astype("float64")


def whole_credits(values):
    """Credits as whole numbers; a value that is not a whole, non-negative number is missing."""
    credits = parse_credits(values).astype("float64")
    return credits.where((credits >= 0) & (credits == credits.round())).astype("Int64")


def buy_class(loadout_value):
    """Buy class of a team from its loadout value: the same bands in every season."""
    value = pd.Series(loadout_value).astype("float64")
    result = pd.Series(None, index=value.index, dtype="object")
    for lowest, name in reversed(BUY_CLASSES):
        result = result.mask(value >= lowest, name)
    return result


def finished(score_a, score_b):
    """True where a final score is a finished map: 13 with at most 11, or overtime won by two."""
    high, low = np.maximum(score_a, score_b), np.minimum(score_a, score_b)
    return ((high == 13) & (low <= 11)) | ((high > 13) & (high - low == 2))


def generated_id(kind, name):
    """A stable ID for a name the season's ID file does not cover."""
    digest = hashlib.sha256(f"{kind}:{name}".encode()).digest()
    return GENERATED_ID_BASE + int.from_bytes(digest[:8], "big") % GENERATED_ID_BASE


def split_of(season):
    """Train on seasons up to LAST_TRAINING_SEASON, validate on the next, test on the rest."""
    if season <= LAST_TRAINING_SEASON:
        return "train"
    return "validation" if season == LAST_TRAINING_SEASON + 1 else "test"


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def mark(maps, reason, failed):
    """Give `reason` to maps that fail this check and have passed every earlier one."""
    failed = pd.Series(failed, index=maps.index).fillna(True).astype(bool)
    maps.loc[maps.reason.isna() & failed, "reason"] = reason


def name_ids(frame, name, identifier):
    """{name: ID} from a season's ID file, for names with exactly one whole-number ID."""
    rows = frame[[name, identifier]].drop_duplicates()
    rows = rows[rows[identifier].str.fullmatch(r"\d+") & ~rows.duplicated(name, keep=False)]
    ids = dict(zip(rows[name], rows[identifier].astype("int64")))
    if any(value >= GENERATED_ID_BASE for value in ids.values()):
        raise ValueError(f"{identifier}: a source ID reaches the range kept for generated IDs")
    return ids


class Identities:
    """IDs for the names of one kind, 'player' or 'team', season by season.

    The match files identify players and teams by name only. A name gets the ID its own
    season's list gives it. If that list has none, it gets the ID the other seasons' lists give
    the name, provided they all give the same one. Otherwise an ID is generated from the name.
    """

    def __init__(self, kind, lists):
        self.kind, self.lists = kind, lists
        found = {}
        for known in lists.values():
            for name, number in known.items():
                found.setdefault(name, set()).add(number)
        self.elsewhere = {name: min(ids) for name, ids in found.items() if len(ids) == 1}

    def source(self, season, name):
        if name in self.lists[season]:
            return "this_seasons_id"
        return "an_id_from_another_season" if name in self.elsewhere else "a_generated_id"

    def of(self, season, names):
        """IDs for a column of names of one season."""
        known = self.lists[season]
        return names.map(
            lambda name: known.get(name)
            or self.elsewhere.get(name)
            or generated_id(self.kind, name)
        ).astype("int64")

    def counts(self, season, names):
        names = sorted(set(names))
        sources = [self.source(season, name) for name in names]
        counts = {f"{self.kind}_names": len(names)}
        for source in ("this_seasons_id", "an_id_from_another_season", "a_generated_id"):
            counts[f"{self.kind}_names_with_{source}"] = sources.count(source)
        return counts


def season_series(season, ids):
    """One row per series in a season's ID file: what the order of play is built from."""
    rows = ids[ids["Match ID"].str.fullmatch(r"\d+")]
    rows = rows.drop_duplicates(MATCH_KEY + ["Match ID"])
    if rows["Match ID"].duplicated().any():
        raise ValueError(f"vct_{season}: a Match ID names more than one series")
    return pd.DataFrame(
        {
            "season": season,
            "tournament": rows.Tournament.to_numpy(),
            "stage": rows.Stage.to_numpy(),
            "match_type": rows["Match Type"].to_numpy(),
            "match_id": rows["Match ID"].astype("int64").to_numpy(),
        }
    )


def checked_maps(t, season, people):
    """Every map of a season with the first check it fails in `reason` (None if it passes).

    Returns the maps, the round winners from the win-method file, the round rows of the maps
    that reached the side check, and the scoreboard rows of the usable maps.
    """
    maps = clean_maps(t["maps_scores"]).reset_index(drop=True)
    maps["reason"] = None
    mark(maps, "no_map_name", maps.no_map_name)
    mark(maps, "showmatch", maps.showmatch)
    mark(maps, "key_occurs_more_than_once", maps.ambiguous_key)

    ids = t["ids"].drop_duplicates()
    numbered = ids[["Tournament ID", "Match ID", "Game ID"]].apply(
        lambda column: column.str.fullmatch(r"\d+")
    )
    ids = ids[numbered.all(axis=1) & ~ids.duplicated(KEY, keep=False)]
    columns = KEY + ["Tournament ID", "Stage ID", "Match ID", "Game ID"]
    maps = maps.merge(ids[columns], "left", KEY, validate="many_to_one")
    mark(maps, "no_single_game_id", maps["Game ID"].isna())
    mark(maps, "score_is_not_a_finished_map", ~finished(maps.a_score, maps.b_score))

    methods = round_winners(t["win_loss_rounds"])
    rebuilt = summarize_rounds(methods, maps)
    maps = maps.merge(rebuilt[KEY + ["sequence_ok"]], "left", KEY)
    mark(maps, "no_round_rows", maps.sequence_ok.isna())
    mark(maps, "rounds_do_not_rebuild_the_score", maps.sequence_ok.ne(True))
    unknown = methods.loc[~methods.method.isin(list(WIN_TYPES)), KEY].drop_duplicates()
    maps = maps.merge(unknown.assign(unknown_method=True), "left", KEY)
    mark(maps, "unknown_win_method", maps.unknown_method.notna())

    maps = maps.merge(first_side_by_method(methods, maps), "left", KEY)
    mark(maps, "no_round_tells_the_sides", maps.first_side_a.isna())
    mark(maps, "rounds_disagree_about_the_sides", maps.first_side_a == "conflict")
    passing = maps.loc[maps.reason.isna(), KEY + ["Team A", "Team B", "first_side_a", "Game ID"]]
    rounds = methods.merge(passing, "inner", KEY)
    rounds["team1_won"] = rounds.winner == rounds["Team A"]
    rounds["team1_side"] = round_side(rounds.first_side_a, rounds["round"]).to_numpy()
    winner_side = rounds.team1_side.where(rounds.team1_won, rounds.team1_side.map(OTHER_SIDE))
    told = rounds.method.map(METHOD_WINNER_SIDE)
    # Regulation rounds agree by construction; this is the check on the overtime swap rule.
    against = rounds[told.notna() & (told != winner_side)][KEY].drop_duplicates()
    maps = maps.merge(against.assign(against_the_rule=True), "left", KEY)
    mark(maps, "rounds_disagree_about_the_sides", maps.against_the_rule.notna())

    board = t["overview"]
    board = board[(board.Map != ALL_MAPS) & (board.Side == "both")]
    board = board.merge(maps.loc[maps.usable, KEY + ["Team A", "Team B"]], "inner", KEY)
    board["team_side"] = np.select(
        [board.Team == board["Team A"], board.Team == board["Team B"]], [1, 2], 0
    )
    for column, source in SCOREBOARD_COUNTS.items():
        board[column] = whole(board[source]).to_numpy()
    board["player_id"] = people.of(season, board.Player).to_numpy()
    per_map = board.assign(
        named=board.Player.str.strip() != "",
        team1=board.team_side == 1,
        team2=board.team_side == 2,
        one_agent=(board.Agents.str.strip() != "") & ~board.Agents.str.contains(","),
        core=board[REQUIRED].notna().all(axis=1),
    ).groupby(KEY, sort=False)
    per_map = per_map.agg(
        board_rows=("Player", "size"),
        names=("Player", "nunique"),
        named=("named", "all"),
        team1=("team1", "sum"),
        team2=("team2", "sum"),
        one_agent=("one_agent", "all"),
        core=("core", "all"),
        player_ids=("player_id", "nunique"),
    )
    maps = maps.merge(per_map.reset_index(), "left", KEY)
    ten = (maps.board_rows == 10) & (maps.names == 10) & maps.named.eq(True)
    mark(maps, "no_scoreboard", maps.board_rows.isna())
    mark(
        maps,
        "scoreboard_is_not_ten_players_five_a_side",
        ~(ten & (maps.team1 == 5) & (maps.team2 == 5)),
    )
    mark(maps, "player_without_one_agent", maps.one_agent.ne(True))
    mark(maps, "player_without_kills_deaths_or_assists", maps.core.ne(True))

    # Team names come from the title: the team columns rename one team from 2023 on.
    parts = maps["Match Name"].str.split(" vs ", regex=False)
    two = parts.str.len() == 2
    maps["team1_name"] = parts.str[0].str.strip().where(two)
    maps["team2_name"] = parts.str[1].str.strip().where(two)
    named = two & (maps.team1_name != "") & (maps.team2_name != "")
    named &= maps.team1_name != maps.team2_name
    # The title lists the teams in the order of the team columns.
    named &= (maps.team1_name == maps["Team A"]) | (maps.team2_name == maps["Team B"])
    mark(maps, "title_does_not_name_the_two_teams", ~named)
    mark(maps, "two_names_share_a_player_id", maps.player_ids != 10)
    return maps, methods, rounds, board


def economy_columns(t, kept, methods, rounds):
    """Loadout value, remaining credits and buy class per team and round, where the file has them.

    Economy is used for a map only if the economy file names the same round winners as the
    win-method file and covers every round, or rounds 1-24 of a map that went to overtime. A
    round gets values only when both teams have both of them. A team with a loadout worth 0
    and 0 credits left cannot happen in play; the file writes that where it has no data, so it
    is read as missing. Returns the columns indexed like `rounds`, and the counts for the
    report.
    """
    economy = round_winners(t["eco_rounds"])
    coverage = economy_coverage(economy, methods, kept)
    good = coverage[coverage.agrees & coverage.coverage.isin(["all", "regulation"])]
    counts = {
        "maps_with_economy": len(good),
        "maps_with_economy_for_regulation_only": int((good.coverage == "regulation").sum()),
        "maps_without_economy_rows": len(kept) - len(coverage),
        "maps_with_partial_economy_left_out": int(
            (coverage.agrees & (coverage.coverage == "partial")).sum()
        ),
        "maps_whose_economy_disagrees_on_winners_left_out": int((~coverage.agrees).sum()),
    }
    covered = good[KEY].merge(kept[KEY + ["Team A", "Team B", "Game ID"]], "inner", KEY)
    values = t["eco_rounds"].merge(covered, "inner", KEY)
    values["round"] = pd.to_numeric(values["Round Number"], errors="coerce")
    values["team"] = np.select(
        [values.Team == values["Team A"], values.Team == values["Team B"]], [1, 2], 0
    )
    values["loadout"] = whole_credits(values["Loadout Value"]).to_numpy()
    values["remaining"] = whole_credits(values["Remaining Credits"]).to_numpy()
    values["placeholder"] = (values.loadout == 0) & (values.remaining == 0)
    values.loc[values.placeholder.fillna(False), ["loadout", "remaining"]] = pd.NA
    values["buy"] = buy_class(values.loadout).to_numpy()
    typed = values[values.loadout.notna()]
    by_type = typed.groupby(["Type", "buy"]).size()
    counts["file_type_by_buy_class"] = {
        kind: {buy: int(count) for buy, count in by_type[kind].items()}
        for kind in sorted(by_type.index.get_level_values(0).unique())
    }
    comparable = typed[typed.Type.isin(list(FILE_BUY_TYPES))]
    same = comparable.Type.map(FILE_BUY_TYPES) == comparable.buy
    edges = [lowest for lowest, _ in BUY_CLASSES]
    counts["team_rounds_whose_file_type_uses_these_bands"] = len(comparable)
    counts["of_those_with_the_same_class"] = int(same.sum())
    counts["of_the_rest_exactly_on_a_band_edge"] = int(comparable.loadout[~same].isin(edges).sum())

    index = ["Game ID", "round"]
    zeros = values.loc[values.placeholder.fillna(False), index].drop_duplicates()
    values = values[(values.team > 0) & ~values.duplicated(index + ["team"], keep=False)]
    wide = values.pivot(index=index, columns="team", values=["loadout", "remaining"])
    wide = wide.reindex(columns=pd.MultiIndex.from_product([["loadout", "remaining"], [1, 2]]))
    wide = wide[wide.notna().all(axis=1)]
    wide.columns = ECONOMY_COLUMNS[:4]
    joined = rounds[index].merge(wide.reset_index(), "left", index)
    joined.index = rounds.index
    for column in list(wide.columns):
        joined[column] = joined[column].astype("Int64")
    joined["Team1_BuyClass"] = buy_class(joined.Team1_LoadoutValue)
    joined["Team2_BuyClass"] = buy_class(joined.Team2_LoadoutValue)
    has = joined.Team1_LoadoutValue.notna()
    in_covered = rounds["Game ID"].isin(covered["Game ID"])
    absent = in_covered & ~has & (rounds["round"] > REGULATION_ROUNDS)
    zero = rounds[index].merge(zeros.assign(zero=True), "left", index).zero.notna().to_numpy()
    zero &= (in_covered & ~has & ~absent).to_numpy()
    counts["rounds_with_economy"] = int(has.sum())
    counts["rounds_without_economy"] = int((~has).sum())
    counts["rounds_without_economy_by_cause"] = {
        "map_has_no_usable_economy": int((~in_covered).sum()),
        "overtime_round_the_file_stops_before": int(absent.sum()),
        "file_has_zero_for_both_loadout_and_credits": int(zero.sum()),
        "a_value_is_missing_or_unreadable": int((in_covered & ~has & ~absent & ~zero).sum()),
    }
    return joined[ECONOMY_COLUMNS], counts


def season_tables(root, season, people, squads):
    """The kept maps, rounds and scoreboard rows of one season, and its part of the report."""
    t = {name: read_table(root, season, name) for name in SOURCE_TABLES}
    missing = [TABLES[name] for name, frame in t.items() if frame is None]
    if missing:
        raise ValueError(f"vct_{season}: missing {missing}")
    maps, methods, rounds, board = checked_maps(t, season, people)
    excluded = maps.reason.value_counts()
    kept = maps[maps.reason.isna()].copy()
    report = {
        "map_rows_in_file": len(t["maps_scores"]),
        "exact_duplicate_rows_dropped": len(t["maps_scores"]) - len(maps),
        "maps": len(maps),
        "maps_kept": len(kept),
        "maps_excluded": len(maps) - len(kept),
        "excluded_by_first_failed_check": {
            reason: int(excluded.get(reason, 0)) for reason in EXCLUSIONS
        },
    }

    for side in ("team1", "team2"):
        kept[f"{side}_id"] = squads.of(season, kept[f"{side}_name"]).to_numpy()
    kept["first_side_b"] = kept.first_side_a.map(OTHER_SIDE)
    games = pd.DataFrame(
        {
            "Season": season,
            "Tournament": kept.Tournament.to_numpy(),
            "Stage": kept.Stage.to_numpy(),
            "MatchType": kept["Match Type"].to_numpy(),
            "TournamentID": kept["Tournament ID"].astype("int64").to_numpy(),
            "SourceStageID": whole(kept["Stage ID"]).to_numpy(),
            "GameID": kept["Game ID"].astype("int64").to_numpy(),
            "MatchID": kept["Match ID"].astype("int64").to_numpy(),
            "Map": kept.Map.to_numpy(),
            "Team1ID": kept.team1_id.to_numpy(),
            "Team2ID": kept.team2_id.to_numpy(),
            "Team1": kept.team1_name.to_numpy(),
            "Team2": kept.team2_name.to_numpy(),
            "Team1_FirstSide": kept.first_side_a.to_numpy(),
            "Team2_FirstSide": kept.first_side_b.to_numpy(),
            "Team1_Rounds": kept.a_score.astype("int64").to_numpy(),
            "Team2_Rounds": kept.b_score.astype("int64").to_numpy(),
            "NumRounds": kept.total_rounds.astype("int64").to_numpy(),
            "GameWinnerSide": np.where(kept.a_score > kept.b_score, 1, 2),
        }
    )

    rounds = rounds.merge(kept[KEY], "inner", KEY).sort_values(["Game ID", "round"])
    rounds = rounds.reset_index(drop=True)
    economy, economy_counts = economy_columns(t, kept, methods, rounds)
    won = rounds.team1_won.astype("int64")
    by_game = rounds["Game ID"]
    round_rows = pd.DataFrame(
        {
            "GameID": by_game.astype("int64"),
            "RoundNumber": rounds["round"].astype("int64"),
            "Team1_PreScore": won.groupby(by_game).cumsum() - won,
            "Team2_PreScore": (1 - won).groupby(by_game).cumsum() - (1 - won),
            "Team1_Side": rounds.team1_side,
            "Team1_RoundWon": won,
            "WinType_POST_ROUND": rounds.method.map(WIN_TYPES),
        }
    ).join(economy)

    columns = KEY + ["Game ID", "a_score", "b_score"]
    rows = board.merge(kept[columns], "inner", KEY)
    kills = t["kills_stats"]
    kills = kills[kills.Map != ALL_MAPS].drop_duplicates()
    kills = kills[~kills.duplicated(KEY + ["Player"], keep=False)]
    kill_columns = list(COUNTED_WHEN_ROW_EXISTS) + list(STATED_WHEN_ROW_EXISTS)
    kills = kills[KEY + ["Player"] + kill_columns].assign(kill_row=True)
    rows = rows.merge(kills, "left", KEY + ["Player"], validate="many_to_one")
    has_row = rows.kill_row.notna().to_numpy()
    team1_won = (rows.a_score > rows.b_score).to_numpy()
    player_rows = {
        "GameID": rows["Game ID"].astype("int64").to_numpy(),
        "PlayerID": rows.player_id.to_numpy(),
        "PlayerName": rows.Player.to_numpy(),
        "TeamSide": rows.team_side.to_numpy(),
        "Agent": rows.Agents.str.strip().to_numpy(),
        "TeamWon": ((rows.team_side == 1).to_numpy() == team1_won).astype("int64"),
        **{column: rows[column].to_numpy() for column in SCOREBOARD_COUNTS},
        "KAST_Percent": fraction(rows["Kill, Assist, Trade, Survive %"]).to_numpy(),
        "HS_Percent": fraction(rows["Headshot %"]).to_numpy(),
        "Rating": decimal(rows.Rating).to_numpy(),
    }
    for source, column in COUNTED_WHEN_ROW_EXISTS.items():
        player_rows[column] = whole(rows[source]).fillna(0).where(has_row).to_numpy()
    for source, column in STATED_WHEN_ROW_EXISTS.items():
        player_rows[column] = whole(rows[source]).where(has_row).to_numpy()
    player_rows = pd.DataFrame(player_rows)[list(COLUMNS["game_players"])]

    optional = [*DETAIL, "PlusMinus", "FKFD_PlusMinus", "KAST_Percent", "HS_Percent", "Rating"]
    optional += list(STATED_WHEN_ROW_EXISTS.values())
    detailed = player_rows[DETAIL].notna().all(axis=1)
    report |= {
        "games": len(games),
        "game_players": len(player_rows),
        "rounds": len(round_rows),
        "overtime_rounds": int((round_rows.RoundNumber > REGULATION_ROUNDS).sum()),
        "economy": economy_counts,
        "scoreboard": {
            "player_rows_with_a_kills_stats_row": int(has_row.sum()),
            "player_rows_without_one": int((~has_row).sum()),
            "games_where_all_ten_have_one": int(
                pd.Series(has_row).groupby(player_rows.GameID.to_numpy()).all().sum()
            ),
            "games_where_all_ten_have_score_damage_and_first_kills": int(
                detailed.groupby(player_rows.GameID).all().sum()
            ),
            "player_rows_missing": {
                column: int(player_rows[column].isna().sum()) for column in optional
            },
        },
        "identity": {
            **people.counts(season, rows.Player),
            **squads.counts(season, pd.concat([kept.team1_name, kept.team2_name])),
            "games_where_a_team_column_differs_from_the_title": int(
                ((kept.team1_name != kept["Team A"]) | (kept.team2_name != kept["Team B"])).sum()
            ),
        },
    }
    series = season_series(season, t["ids"])
    return games, round_rows, player_rows, series, map_numbers(maps), report


def map_numbers(maps):
    """Game ID -> its number among the maps its series played, kept or not.

    The maps file holds the maps that were played. The ID file is not used for the count: from
    2023 it also lists maps of a series that ended before they were needed.
    """
    played = maps[maps["Game ID"].notna()].drop_duplicates("Game ID")
    game = played["Game ID"].astype("int64")
    number = game.groupby(played["Match ID"]).rank(method="first").astype("int64")
    count = game.groupby(played["Match ID"]).transform("size")
    return pd.DataFrame({"GameID": game, "MapNumber": number, "MapsPlayed": count})


def order_report(ordered, rules, kept_ids):
    """How each season's series were placed, and what decided when the names could not."""
    report = {}
    for season, part in ordered.groupby("season"):
        stage_read = part.stage.map(lambda name: read_stage(name).family is not None)
        tournament_read = part.tournament.map(lambda name: read_tournament(name).kind is not None)
        stages = part.groupby("tournament").stage.transform("nunique")
        by_id = part.sort_values("match_id").match_id.to_numpy()
        kept = part.match_id.isin(kept_ids)
        unplaced = ~part.bracket_placed
        report[int(season)] = {
            "series_ordered": len(part),
            "series_kept": int(kept.sum()),
            "round_name_gives_a_bracket_position": int(part.bracket_placed.sum()),
            "round_name_gives_none_so_match_id_orders_it_within_its_stage": int(unplaced.sum()),
            "of_those_kept": int((unplaced & kept).sum()),
            "stage_name_read_by_a_rule": int(stage_read.sum()),
            "stage_name_unread_in_a_tournament_with_several_stages": int(
                (~stage_read & (stages > 1)).sum()
            ),
            "tournament_name_read_by_a_rule": int(tournament_read.sum()),
            "tournament_name_unread_so_match_id_places_the_tournament": int(
                (~tournament_read).sum()
            ),
            "no_name_rule_applies_so_match_id_alone_decides": int(
                (unplaced & ~stage_read & ~tournament_read).sum()
            ),
            "series_whose_place_differs_from_match_id_order": int(
                (part.match_id.to_numpy() != by_id).sum()
            ),
            "rules_used": rules[int(season)],
        }
    return report


def build(root):
    """All seasons under `root` as {table name: frame}, and the quality report."""
    found = seasons(root)
    if not found:
        raise ValueError(f"No vct_<year> directories in {root}")
    lists = {"player": {}, "team": {}}
    for season in found:
        for kind, table, name in (
            ("player", "players_ids", "Player"),
            ("team", "teams_ids", "Team"),
        ):
            frame = read_table(root, season, table)
            if frame is None:
                raise ValueError(f"vct_{season}: missing {TABLES[table]}")
            lists[kind][season] = name_ids(frame, name, f"{name} ID")
    people, squads = Identities("player", lists["player"]), Identities("team", lists["team"])
    games, rounds, players, series, numbers = [], [], [], [], []
    by_season = {}
    for season in found:
        game, round_rows, player_rows, listed, number, by_season[season] = season_tables(
            root, season, people, squads
        )
        games.append(game)
        rounds.append(round_rows)
        players.append(player_rows)
        series.append(listed)
        numbers.append(number)
    games = pd.concat(games, ignore_index=True)
    rounds = pd.concat(rounds, ignore_index=True)
    players = pd.concat(players, ignore_index=True)
    series = pd.concat(series, ignore_index=True)
    numbers = pd.concat(numbers, ignore_index=True)
    for frame, column in ((games, "GameID"), (numbers, "GameID"), (series, "match_id")):
        if frame[column].duplicated().any():
            raise ValueError(f"{column} is not unique across seasons")
    for column in ("MatchID", "TournamentID"):
        if games.groupby(column).Season.nunique().max() > 1:
            raise ValueError(f"A {column} is used in more than one season")

    ordered, rules = order_series(series)
    place = ordered.set_index("match_id").position
    matches = games.drop_duplicates("MatchID").copy()
    matches["Sequence"] = matches.MatchID.map(place).rank(method="first").astype("int64")
    games = games.merge(matches[["MatchID", "Sequence"]], "left", "MatchID")
    games = games.rename(columns={"Sequence": "MatchSequence"})
    games = games.merge(numbers, "left", "GameID", validate="one_to_one")
    games = games.sort_values(["MatchSequence", "GameID"]).reset_index(drop=True)
    games["Sequence"] = np.arange(1, len(games) + 1)

    stage_key = ["Season", "TournamentID", "Stage"]
    stages = games.groupby(stage_key, as_index=False).SourceStageID.agg(
        lambda group: group.iloc[0] if group.nunique(dropna=False) == 1 else pd.NA
    )
    stages = stages.sort_values(stage_key).reset_index(drop=True)
    stages["StageID"] = np.arange(1, len(stages) + 1)
    games = games.merge(stages[stage_key + ["StageID"]], "left", stage_key)
    matches = matches.merge(stages[stage_key + ["StageID"]], "left", stage_key)
    matches["Split"] = matches.Season.map(split_of)
    tournaments = games.drop_duplicates("TournamentID")
    if games.groupby("TournamentID").Tournament.nunique().max() > 1:
        raise ValueError("A Tournament ID has more than one name")

    # A team or a player keeps the name of its latest appearance.
    game_order = games.set_index("GameID").Sequence
    sides = pd.concat(
        [
            games[["Sequence", f"Team{side}ID", f"Team{side}"]].set_axis(
                ["Sequence", "TeamID", "Team"], axis=1
            )
            for side in (1, 2)
        ]
    )
    teams = sides.sort_values(["Sequence", "Team"]).drop_duplicates("TeamID", keep="last")
    people = players.assign(Sequence=players.GameID.map(game_order))
    people = people.sort_values(["Sequence", "PlayerName"])
    people = people.drop_duplicates("PlayerID", keep="last")
    for frame, name, identifier, kind in (
        (sides, "Team", "TeamID", "team"),
        (players, "PlayerName", "PlayerID", "player"),
    ):
        made = frame[frame[identifier] >= GENERATED_ID_BASE]
        if made.groupby(identifier)[name].nunique().max() > 1:
            raise ValueError(f"Two {kind} names were given the same generated ID")
    teams = teams.assign(SourceTeamID=teams.TeamID.where(teams.TeamID < GENERATED_ID_BASE))
    people = people.assign(
        SourcePlayerID=people.PlayerID.where(people.PlayerID < GENERATED_ID_BASE)
    )

    players = players.assign(Sequence=players.GameID.map(game_order))
    players = players.sort_values(["Sequence", "TeamSide", "PlayerID"])
    rounds = rounds.assign(Sequence=rounds.GameID.map(game_order))
    rounds = rounds.sort_values(["Sequence", "RoundNumber"])
    frames = {
        "tournaments": tournaments.sort_values("TournamentID"),
        "stages": stages,
        "matches": matches.sort_values("Sequence"),
        "teams": teams.sort_values("TeamID"),
        "players": people.sort_values("PlayerID"),
        "games": games,
        "game_players": players,
        "rounds": rounds,
    }
    tables = {}
    for name, frame in frames.items():
        frame = frame[list(COLUMNS[name])].reset_index(drop=True)
        tables[name] = frame.astype({c: DTYPES[kind] for c, kind in COLUMNS[name].items()})

    for season, report in by_season.items():
        mine = games[games.Season == season]
        played = mine.groupby("MatchID").MapsPlayed.first()
        kept_maps = mine.groupby("MatchID").size()
        report["series"] = {
            "in_id_file": int((series.season == season).sum()),
            "kept": len(kept_maps),
            "kept_with_every_map_played": int((kept_maps == played).sum()),
            "kept_missing_a_map_played": int((kept_maps < played).sum()),
        }
    tally = {name: len(frame) for name, frame in tables.items()}
    report = {
        "seasons": {str(season): by_season[season] for season in found},
        "splits": {
            split: {
                "seasons": [season for season in found if split_of(season) == split],
                "matches": int((tables["matches"].Split == split).sum()),
                "games": int(games.Season.map(split_of).eq(split).sum()),
            }
            for split in ("train", "validation", "test")
        },
        "order": {
            str(season): part
            for season, part in order_report(ordered, rules, set(matches.MatchID)).items()
        },
        "source_files": {
            f"vct_{season}/{TABLES[name]}": file_hash(Path(root) / f"vct_{season}" / TABLES[name])
            for season in found
            for name in SOURCE_TABLES
        },
        "rows": tally,
    }
    return tables, report


def write(tables, report, output):
    """Save the tables as CSV and the report, with each file's hash, in `output`."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name in COLUMNS:
        path = output / f"{name}.csv"
        tables[name].to_csv(path, index=False, lineterminator="\n")
        hashes[name] = file_hash(path)
    # One value that changes whenever any table changes: what a database was imported from.
    revision = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    report = {**report, "table_hashes": hashes, "revision": revision}
    (output / REPORT_NAME).write_text(json.dumps(report, indent=2) + "\n")
    return report


def load(directory):
    """The tables and report that write() saved. Raises if a file has changed since."""
    directory = Path(directory)
    report = json.loads((directory / REPORT_NAME).read_text())
    tables = {}
    for name, columns in COLUMNS.items():
        path = directory / f"{name}.csv"
        if file_hash(path) != report["table_hashes"][name]:
            raise ValueError(f"{path.name} does not match {REPORT_NAME}")
        # Only an empty cell is missing: a player can be called "NA" or "null".
        frame = pd.read_csv(
            path,
            dtype={column: DTYPES[kind] for column, kind in columns.items()},
            keep_default_na=False,
            na_values={column: [""] for column in columns},
        )
        if list(frame.columns) != list(columns) or len(frame) != report["rows"][name]:
            raise ValueError(f"{path.name} does not have the columns and rows of {REPORT_NAME}")
        tables[name] = frame
    return tables, report
