"""The order of play is built from names; Match ID decides only what the names leave open."""

import pandas as pd
import pytest

from ml.preprocessing.vct import LAST
from ml.preprocessing.vct_order import (
    constrained_order,
    double_elimination_steps,
    league_floors,
    order_series,
    stage_before,
    tournament_before,
)


def ordered_ids(rows):
    """Match IDs in the order of play, from rows of (season, tournament, stage, round, ID)."""
    columns = ["season", "tournament", "stage", "match_type", "match_id"]
    result, _ = order_series(pd.DataFrame(rows, columns=columns))
    assert result.position.to_list() == list(range(len(rows)))
    return result.match_id.to_list()


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Open Qualifier", "Main Event"),
        ("Open Qualifier", "Closed Qualifier"),
        ("Closed Qualifier", "Group Stage"),
        ("Group Stage", "Playoffs"),
        ("Regular Season", "Playoffs"),
        ("Swiss Stage", "Playoffs"),
        ("Play-Ins", "Playoffs"),
        ("Playoffs", "Grand Finals"),
        # 2021 Europe: the open qualifier ends in "Qualifier Playoffs"; the play-in follows.
        ("Open Qualifier", "Qualifier Playoffs"),
        ("Qualifier Playoffs", "Qualifier Play-In"),
        ("Qualifier Play-in", "Main Event"),
        ("Open Qualifier #2", "Last Chance Qualifier"),
        ("Last Chance Qualifier", "Finals"),
        ("India Qualifier 1", "Wildcard Qualifier"),
        ("Wildcard Qualifier", "Playoffs"),
        ("Group Stage (Seeding)", "Group Stage (Main)"),
        ("Qualifier Day 1", "Qualifier Day 2"),
        ("Open Qualifier: Round of 24", "Open Qualifier: Round of 12"),
        ("Open Qualifier: LAN", "Main Event: LAS"),
    ],
)
def test_stage_names_that_give_an_order(first, second):
    assert stage_before(first, second)
    assert not stage_before(second, first)


def test_numbered_qualifiers_run_open_then_closed_in_each_cycle():
    cycle = ["Open Qualifier #1", "Closed Qualifier #1", "Open Qualifier #2", "Closed Qualifier #2"]
    for earlier, first in enumerate(cycle):
        for later, second in enumerate(cycle):
            assert stage_before(first, second) == (earlier < later)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        # Play-ins come before the group stage in one tournament and after it in another.
        ("Play-Ins", "Group Stage"),
        ("Main Event: LAN", "Main Event: LAS"),
        ("Group Stage", "Promotion"),
        ("GCC and Iraq", "North Africa"),
        ("Playoffs", "Playoffs"),
        # An unnumbered and a numbered open qualifier: the names do not say which is first.
        ("Open Qualifier", "Closed Qualifier #1"),
    ],
)
def test_stage_names_that_give_no_order(first, second):
    assert not stage_before(first, second)
    assert not stage_before(second, first)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("VCT 2025: Pacific Kickoff", "VCT 2025: Pacific Stage 1"),
        ("Champions Tour 2024: EMEA Stage 1", "Champions Tour 2024: EMEA Stage 2"),
        ("VCT 2025: Pacific Stage 2", "Valorant Champions 2025"),
        ("Valorant Masters Toronto 2025", "Valorant Champions 2025"),
        (
            "Champions Tour Brazil Stage 1: Challengers 2",
            "Champions Tour Brazil Stage 1: Challengers 3",
        ),
        (
            "Champions Tour Brazil Stage 1: Challengers 3",
            "Champions Tour Brazil Stage 1: Masters",
        ),
        (
            "Champions Tour Europe Stage 1: Challengers 3",
            "Champions Tour Europe Stage 2: Challengers 1",
        ),
        (
            "Champions Tour Stage 2: EMEA Challengers Playoffs",
            "Champions Tour Stage 3: EMEA Challengers Playoffs",
        ),
        (
            "Champions Tour Philippines Stage 1: Challengers 2",
            "Champions Tour Philippines Stage 2: Challengers 1",
        ),
    ],
)
def test_tournament_names_that_give_an_order(first, second):
    assert tournament_before(first, second)
    assert not tournament_before(second, first)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        # Leagues of different regions run at the same time.
        ("VCT 2025: Pacific Kickoff", "VCT 2025: EMEA Stage 1"),
        ("VCT 2025: Pacific Stage 1", "Valorant Masters Toronto 2025"),
        ("Champions Tour Brazil Stage 1: Challengers 1", "Champions Tour Korea Stage 2: Masters"),
        ("Oceania Tour: Stage 02", "Oceania Tour: Stage 03"),
        ("Valorant Champions 2025", "Valorant Champions 2025"),
    ],
)
def test_tournament_names_that_give_no_order(first, second):
    assert not tournament_before(first, second)
    assert not tournament_before(second, first)


def test_constrained_order_follows_priority_until_a_pair_says_otherwise():
    assert constrained_order([30, 10, 20], []) == [1, 2, 0]
    # Position 1 has the lowest priority value but must wait for positions 0 and 2.
    assert constrained_order([30, 10, 20], [([0, 2], [1])]) == [2, 0, 1]
    assert constrained_order([1, 2], [([], [0]), ([1], [])]) == [0, 1]


def test_constrained_order_refuses_rules_that_contradict_each_other():
    with pytest.raises(ValueError, match="contradict"):
        constrained_order([1, 2], [([0], [1]), ([1], [0])])


def test_match_id_orders_series_the_names_say_nothing_about():
    rows = [
        (2024, "Cup", "Group Stage", "Group A", 30),
        (2024, "Cup", "Group Stage", "Group B", 10),
        (2024, "Cup", "Group Stage", "Group A", 20),
    ]
    assert ordered_ids(rows) == [10, 20, 30]


def test_a_final_created_before_its_semifinals_is_still_played_last():
    rows = [
        (2024, "Cup", "Playoffs", "Grand Final", 1),
        (2024, "Cup", "Playoffs", "Semifinals", 3),
        (2024, "Cup", "Playoffs", "Quarterfinals", 4),
        (2024, "Cup", "Playoffs", "Semifinals", 2),
    ]
    assert ordered_ids(rows) == [4, 2, 3, 1]


def test_the_lower_bracket_waits_for_the_upper_rounds_that_feed_it():
    rows = [
        (2024, "Cup", "Playoffs", "Lower Round 1", 1),
        (2024, "Cup", "Playoffs", "Lower Final", 2),
        (2024, "Cup", "Playoffs", "Upper Semifinals", 3),
        (2024, "Cup", "Playoffs", "Upper Final", 4),
        (2024, "Cup", "Playoffs", "Grand Final", 5),
    ]
    assert ordered_ids(rows) == [3, 1, 4, 2, 5]


def test_plain_knockout_rounds_stop_the_guess_at_the_first_upper_round():
    upper = {("upper knockout", ""): {-4: [0], -2: [1]}, ("lower numbered", ""): {1: [2]}}
    assert double_elimination_steps(upper) == [([0], [2])]
    # "Quarterfinals" could be the real first round, so only the two finals are linked.
    with_plain = {**upper, ("knockout", ""): {-8: [3]}, ("lower numbered", ""): {LAST - 1: [2]}}
    assert double_elimination_steps(with_plain) == [([1], [2])]


def test_stage_names_outrank_match_ids():
    rows = [
        (2021, "Cup", "Main Event", "Quarterfinals", 1),
        (2021, "Cup", "Open Qualifier", "Round of 16", 5),
        (2021, "Cup", "Open Qualifier", "Round of 32", 6),
    ]
    assert ordered_ids(rows) == [6, 5, 1]


def test_tournament_names_outrank_match_ids():
    rows = [
        (2021, "Champions Tour Brazil Stage 1: Challengers 2", "Main Event", "Grand Final", 1),
        (2021, "Champions Tour Brazil Stage 1: Challengers 1", "Main Event", "Grand Final", 2),
        (2021, "Valorant Champions 2021", "Playoffs", "Grand Final", 0),
    ]
    assert ordered_ids(rows) == [2, 1, 0]


def test_a_league_whose_pages_were_created_early_does_not_jump_an_event_between_phases():
    # 2024: the Pacific Stage 2 pages carry Stage 1 IDs, below the Masters played in between.
    rows = [
        (2024, "Champions Tour 2024: Pacific Stage 1", "Regular Season", "Week 1", 100),
        (2024, "Champions Tour 2024: Pacific Stage 2", "Regular Season", "Week 1", 101),
        (2024, "Champions Tour 2024: EMEA Stage 1", "Regular Season", "Week 1", 110),
        (2024, "Champions Tour 2024: Masters Shanghai", "Playoffs", "Grand Final", 200),
        (2024, "Champions Tour 2024: EMEA Stage 2", "Regular Season", "Week 1", 300),
        (2024, "Champions Tour 2024: Americas Stage 2", "Regular Season", "Week 1", 310),
    ]
    frame = pd.DataFrame(rows, columns=["season", "tournament", "stage", "match_type", "match_id"])
    assert league_floors(frame)["Champions Tour 2024: Pacific Stage 2"] == 300
    assert ordered_ids(rows) == [100, 110, 200, 101, 300, 310]


def test_seasons_follow_each_other_and_report_what_decided():
    rows = [
        (2022, "Cup", "Playoffs", "Grand Final", 5),
        (2021, "Cup", "Group Stage", "Group A", 9),
        (2021, "Cup", "Playoffs", "Semifinals", 8),
    ]
    columns = ["season", "tournament", "stage", "match_type", "match_id"]
    result, used = order_series(pd.DataFrame(rows, columns=columns))
    assert result.match_id.to_list() == [9, 8, 5]
    assert result.bracket_placed.to_list() == [False, True, True]
    assert used[2021]["stage_pairs"] == 1
    assert used[2022] == {
        "tournament_pairs": 0,
        "stage_pairs": 0,
        "bracket_steps": 0,
        "bracket_links": 0,
        "series_lifted_to_a_league_floor": 0,
    }


def test_two_series_cannot_share_a_match_id():
    rows = [(2024, "Cup", "Playoffs", "Final", 1), (2024, "Cup", "Playoffs", "Semifinals", 1)]
    with pytest.raises(ValueError, match="unique"):
        ordered_ids(rows)
