"""Hand-built rows in the VCT dataset's layout check each rule; they are not match data."""

import pandas as pd
import pytest

from ml.preprocessing.vct import (
    KEY,
    PLAYER_BASICS,
    PLAYER_DETAIL,
    bracket_positions,
    clean_maps,
    economy_coverage,
    first_side_by_method,
    parse_credits,
    round_side,
    round_winners,
    scoreboard_summary,
    summarize_rounds,
)

# Alpha wins 13-11: 7-5 in the first half, 6-6 in the second.
REGULATION = list("AAAAAAABBBBB" + "AAAAAABBBBBB")
# 12-12 after regulation, then Alpha takes both overtime rounds: 14-12.
OVERTIME = list("AAAAAABBBBBB" + "BBBBBBAAAAAA" + "AA")


def key(map_name):
    return {
        "Tournament": "Cup",
        "Stage": "Playoffs",
        "Match Type": "Final",
        "Match Name": "Alpha vs Beta",
        "Map": map_name,
    }


def score_row(map_name, winners, **changes):
    """A maps_scores.csv row that agrees with a list of round winners ('A' or 'B').

    As in the real file, Team A's "Attacker" column holds its first-half wins and Team B's
    holds its second-half wins, whichever side each team actually played.
    """
    first, second, extra = winners[:12], winners[12:24], winners[24:]
    row = {
        **key(map_name),
        "Team A": "Alpha",
        "Team A Score": str(winners.count("A")),
        "Team A Attacker Score": str(first.count("A")),
        "Team A Defender Score": str(second.count("A")),
        "Team A Overtime Score": str(extra.count("A")) if extra else "",
        "Team B": "Beta",
        "Team B Score": str(winners.count("B")),
        "Team B Attacker Score": str(second.count("B")),
        "Team B Defender Score": str(first.count("B")),
        "Team B Overtime Score": str(extra.count("B")) if extra else "",
        "Duration": "",
    }
    return {**row, **changes}


def round_rows(map_name, winners, methods=None):
    """A Win row and a Loss row per round, as in win_loss_methods_round_number.csv."""
    rows = []
    for number, winner in enumerate(winners, start=1):
        for team, letter in (("Alpha", "A"), ("Beta", "B")):
            rows.append(
                {
                    **key(map_name),
                    "Round Number": str(number),
                    "Team": team,
                    "Method": (methods or {}).get(number, "Elimination"),
                    "Outcome": "Win" if letter == winner else "Loss",
                }
            )
    return rows


def rebuilt(scores, rounds):
    maps = clean_maps(pd.DataFrame(scores))
    winners = round_winners(pd.DataFrame(rounds))
    return maps, winners, summarize_rounds(winners, maps).set_index("Map")


def test_parse_credits_reads_both_seasons_formats():
    parsed = parse_credits(["3.9k", "3900.0", "0", " 400 ", "22.6k", ""])
    assert parsed.iloc[:5].tolist() == [3900.0, 3900.0, 0.0, 400.0, 22600.0]
    assert pd.isna(parsed.iloc[5])


def test_clean_maps_flags_rows_that_cannot_be_used():
    rows = [
        score_row("Ascent", REGULATION),
        score_row("Ascent", REGULATION),  # exact duplicate: dropped
        score_row("Bind", REGULATION),
        score_row("Bind", OVERTIME),  # same key, different map: both ambiguous
        score_row("", REGULATION),
        score_row("Haven", REGULATION, Stage="Showmatch"),
        score_row("Split", OVERTIME),
    ]
    maps = clean_maps(pd.DataFrame(rows))
    assert len(maps) == 6
    assert maps.ambiguous_key.sum() == 2
    assert maps.no_map_name.sum() == 1
    assert maps.showmatch.sum() == 1
    assert maps.loc[maps.usable, "Map"].tolist() == ["Ascent", "Split"]
    split = maps[maps.Map == "Split"].iloc[0]
    assert (split.a_score, split.b_score, split.total_rounds) == (14, 12, 26)
    assert (split.a_overtime, split.b_overtime) == (2, 0)
    assert maps.parts_add_up.all()


def test_rounds_that_match_the_score_are_rebuilt_including_overtime():
    scores = [score_row("Ascent", REGULATION), score_row("Split", OVERTIME)]
    rounds = round_rows("Ascent", REGULATION) + round_rows("Split", OVERTIME)
    _, winners, summary = rebuilt(scores, rounds)
    assert len(winners) == 24 + 26 and winners.well_formed.all()
    assert summary.sequence_ok.all()
    ascent, split = summary.loc["Ascent"], summary.loc["Split"]
    assert (ascent.a_wins, ascent.b_wins) == (13, 11)
    assert (ascent.a_first_half, ascent.a_second_half, ascent.a_extra) == (7, 6, 0)
    assert (split.a_first_half, split.a_second_half, split.a_extra) == (6, 6, 2)
    assert (split.b_first_half, split.b_second_half, split.b_extra) == (6, 6, 0)


def test_a_missing_round_fails_the_rebuild():
    rounds = [row for row in round_rows("Ascent", REGULATION) if row["Round Number"] != "5"]
    _, _, summary = rebuilt([score_row("Ascent", REGULATION)], rounds)
    assert not summary.loc["Ascent"].contiguous
    assert not summary.loc["Ascent"].sequence_ok


def test_a_round_with_two_winners_fails_the_rebuild():
    rounds = round_rows("Ascent", REGULATION)
    rounds[1]["Outcome"] = "Win"  # round 1 now has two Win rows and no Loss row
    _, winners, summary = rebuilt([score_row("Ascent", REGULATION)], rounds)
    assert not winners[winners["round"] == 1].well_formed.iloc[0]
    assert not summary.loc["Ascent"].sequence_ok


def test_wins_that_differ_from_the_score_fail_the_rebuild():
    score = score_row("Ascent", REGULATION, **{"Team A Score": "12", "Team B Score": "12"})
    _, _, summary = rebuilt([score], round_rows("Ascent", REGULATION))
    assert summary.loc["Ascent"].contiguous
    assert not summary.loc["Ascent"].totals_ok
    assert not summary.loc["Ascent"].sequence_ok


def test_an_overtime_split_that_differs_fails_the_rebuild():
    changes = {"Team A Overtime Score": "1", "Team B Overtime Score": "1"}
    _, _, summary = rebuilt(
        [score_row("Split", OVERTIME, **changes)], round_rows("Split", OVERTIME)
    )
    assert summary.loc["Split"].totals_ok
    assert not summary.loc["Split"].overtime_ok
    assert not summary.loc["Split"].sequence_ok


def test_a_winner_outside_the_two_teams_fails_the_rebuild():
    rounds = round_rows("Ascent", REGULATION)
    for row in rounds:
        if row["Team"] == "Beta":
            row["Team"] = "Gamma"
    _, _, summary = rebuilt([score_row("Ascent", REGULATION)], rounds)
    assert summary.loc["Ascent"].outsiders == 11
    assert not summary.loc["Ascent"].sequence_ok


@pytest.mark.parametrize(
    "methods, expected",
    [
        ({2: "Detonated"}, "attack"),  # Alpha won round 2 by detonation: it attacked first
        ({2: "Defused"}, "defend"),
        ({2: "Time Expiry (No Plant)"}, "defend"),
        ({8: "Detonated"}, "defend"),  # Beta won round 8 attacking, so Alpha defended first
        ({13: "Detonated"}, "defend"),  # Alpha attacks in the second half: it defended first
        ({19: "Defused"}, "defend"),  # Beta defends in the second half: Alpha defended first
        ({2: "Detonated", 13: "Defused", 20: "Detonated"}, "attack"),
        ({2: "Detonated", 3: "Defused"}, "conflict"),
    ],
)
def test_first_side_follows_from_how_rounds_were_won(methods, expected):
    maps = clean_maps(pd.DataFrame([score_row("Ascent", REGULATION)]))
    rounds = round_winners(pd.DataFrame(round_rows("Ascent", REGULATION, methods)))
    votes = first_side_by_method(rounds, maps)
    assert votes.first_side_a.tolist() == [expected]
    assert votes.telling_rounds.tolist() == [len(methods)]


def test_eliminations_and_overtime_rounds_say_nothing_about_the_first_side():
    maps = clean_maps(pd.DataFrame([score_row("Split", OVERTIME)]))
    rounds = round_winners(pd.DataFrame(round_rows("Split", OVERTIME, {25: "Detonated"})))
    assert first_side_by_method(rounds, maps).empty


def test_round_side_swaps_at_half_time_and_every_round_in_overtime():
    numbers = [1, 12, 13, 24, 25, 26, 27, 28]
    expected = ["attack", "attack", "defend", "defend", "attack", "defend", "attack", "defend"]
    assert round_side(["attack"] * 8, numbers).tolist() == expected
    other = {"attack": "defend", "defend": "attack"}
    assert round_side(["defend"] * 8, numbers).tolist() == [other[side] for side in expected]
    assert round_side(["conflict", "conflict"], [1, 13]).tolist() == ["conflict", "conflict"]


def economy_rows(map_name, winners):
    return [
        {name: value for name, value in row.items() if name != "Method"}
        for row in round_rows(map_name, winners)
    ]


def test_economy_coverage_tells_full_regulation_only_and_partial_maps_apart():
    scores = [score_row(name, OVERTIME) for name in ("Ascent", "Bind", "Haven", "Split")]
    rounds = [
        row for name in ("Ascent", "Bind", "Haven", "Split") for row in round_rows(name, OVERTIME)
    ]
    maps, methods, summary = rebuilt(scores, rounds)
    flipped = economy_rows("Split", OVERTIME)
    flipped[0]["Outcome"], flipped[1]["Outcome"] = "Loss", "Win"  # round 1 names Beta
    economy = round_winners(
        pd.DataFrame(
            economy_rows("Ascent", OVERTIME)
            + economy_rows("Bind", OVERTIME)[: 24 * 2]
            + economy_rows("Haven", OVERTIME)[: 10 * 2]
            + flipped
        )
    )
    coverage = economy_coverage(economy, methods, summary.reset_index()).set_index("Map")
    assert coverage.coverage.to_dict() == {
        "Ascent": "all",
        "Bind": "regulation",
        "Haven": "partial",
        "Split": "all",
    }
    assert coverage.agrees.to_dict() == {
        "Ascent": True,
        "Bind": True,
        "Haven": True,
        "Split": False,
    }
    assert coverage.economy_rounds.to_dict() == {"Ascent": 26, "Bind": 24, "Haven": 10, "Split": 26}


def scoreboard(map_name, players=10):
    """overview.csv and kills_stats.csv rows for one map: `players` players, five a team."""
    overview, kill_stats = [], []
    for number in range(players):
        team = "Alpha" if number < 5 else "Beta"
        player = {**key(map_name), "Player": f"player{number}", "Team": team}
        stats = dict.fromkeys(PLAYER_BASICS + PLAYER_DETAIL, "1")
        for side in ("both", "attack", "defend"):
            overview.append({**player, **stats, "Side": side})
        kill_stats.append(player)
    return overview, kill_stats


def test_scoreboard_summary_grades_how_complete_a_map_is():
    maps = clean_maps(
        pd.DataFrame([score_row(name, REGULATION) for name in ("Ascent", "Bind", "Haven", "Split")])
    )
    overview, kill_stats = [], []
    for name, players in (("Ascent", 10), ("Bind", 10), ("Haven", 10), ("Split", 9)):
        rows, extra = scoreboard(name, players)
        overview += rows
        kill_stats += extra
    # Bind lacks one player's clutch and plant row; Haven lacks one player's damage.
    kill_stats = [row for row in kill_stats if (row["Map"], row["Player"]) != ("Bind", "player3")]
    for row in overview:
        if (row["Map"], row["Player"], row["Side"]) == ("Haven", "player7", "both"):
            row["Average Damage Per Round"] = ""
    summary = scoreboard_summary(pd.DataFrame(overview), pd.DataFrame(kill_stats), maps)
    summary = summary.set_index("Map")
    assert summary.players.to_dict() == {"Ascent": 10, "Bind": 10, "Haven": 10, "Split": 9}
    assert summary.ten_players.to_dict() == {
        "Ascent": True,
        "Bind": True,
        "Haven": True,
        "Split": False,
    }
    assert summary.basics_ok.to_dict() == summary.ten_players.to_dict()
    assert summary.full_ok.to_dict() == {
        "Ascent": True,
        "Bind": False,
        "Haven": False,
        "Split": False,
    }


def test_scoreboard_summary_needs_five_players_on_each_of_the_maps_teams():
    maps = clean_maps(pd.DataFrame([score_row("Ascent", REGULATION)]))
    overview, kill_stats = scoreboard("Ascent")
    for row in overview:
        if row["Player"] == "player9":
            row["Team"] = "Alpha"
    summary = scoreboard_summary(pd.DataFrame(overview), pd.DataFrame(kill_stats), maps)
    assert not summary.ten_players.iloc[0]


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Week 3", [("week", "", 3)]),
        ("Opening (B)", [("group", "B", 1)]),
        ("Winner's (B)", [("group", "B", 2)]),
        ("Elimination (B)", [("group", "B", 2)]),
        ("Decider (B)", [("group", "B", 3)]),
        ("Round 2 (1-0)", [("numbered round", "", 2)]),
        ("Round of 16", [("knockout", "", -16)]),
        ("Quarterfinals", [("knockout", "", -8)]),
        ("Semi Finals", [("knockout", "", -4)]),
        ("Upper Semifinals", [("upper knockout", "", -4)]),
        ("Upper Final", [("upper knockout", "", -2)]),
        ("Upper Round 1", [("upper numbered", "", 1)]),
        ("Lower Round 2", [("lower numbered", "", 2)]),
        ("Lower Bracket Round 1", [("lower numbered", "", 1)]),
        ("Lower Final", [("lower numbered", "", 9999)]),
        ("Group A", []),
        ("Showmatch", []),
    ],
)
def test_bracket_positions_reads_round_names(name, expected):
    assert bracket_positions(name) == expected


def test_a_grand_final_comes_last_in_every_track():
    positions = dict((track, rank) for track, _, rank in bracket_positions("Grand Final"))
    assert positions["knockout"] > bracket_positions("Semifinals")[0][2]
    assert positions["upper knockout"] > bracket_positions("Upper Final")[0][2]
    assert positions["lower numbered"] > bracket_positions("Lower Final")[0][2]
    assert positions["upper numbered"] > bracket_positions("Upper Round 3")[0][2]


def test_key_names_the_five_columns_every_match_file_shares():
    assert KEY == ["Tournament", "Stage", "Match Type", "Match Name", "Map"]
