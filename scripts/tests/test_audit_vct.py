"""Small artificial inputs check the audit's own arithmetic; they are not match data."""

import pandas as pd

from scripts.audit_vct import (
    add_counts,
    bracket_order,
    named_before,
    order_violations,
    stage_order,
    tally,
)


def test_order_violations_counts_pairs_ranked_first_but_valued_later():
    # Ranks 1, 1, 2, 3 give five pairs in different ranks; only (rank 2, rank 3) is reversed.
    assert order_violations([1, 1, 2, 3], [10, 11, 30, 20]) == (5, 1)
    assert order_violations([1, 2], [5, 5]) == (1, 0)
    assert order_violations([4], [1]) == (0, 0)


def test_named_before_orders_only_tournaments_whose_names_say_so():
    kickoff, stage_1 = "VCT 2025: Pacific Kickoff", "VCT 2025: Pacific Stage 1"
    league = "kickoff_then_stage_1_then_stage_2_in_a_region"
    assert named_before(kickoff, stage_1) == [league]
    assert named_before(stage_1, kickoff) == []
    assert named_before(kickoff, "VCT 2025: EMEA Stage 1") == []
    assert named_before(stage_1, "Valorant Champions 2025") == ["everything_before_champions"]
    assert named_before("Valorant Champions 2025", stage_1) == []
    challengers = "challengers_in_stage_and_number_order_in_a_region"
    first = "Champions Tour Brazil Stage 1: Challengers 2"
    assert named_before(first, "Champions Tour Brazil Stage 1: Challengers 3") == [challengers]
    assert named_before(first, "Champions Tour Brazil Stage 2: Challengers 1") == [challengers]
    assert named_before(first, "Champions Tour Brazil Stage 1: Challengers 1") == []
    assert named_before(first, "Champions Tour Korea Stage 2: Challengers 1") == []


def test_add_counts_sums_nested_counts():
    total = add_counts({}, {"rows": 2, "by_type": {"a": 1}})
    add_counts(total, {"rows": 3, "by_type": {"a": 4, "b": 5}, "new": 1})
    assert total == {"rows": 5, "by_type": {"a": 5, "b": 5}, "new": 1}


def test_tally_sorts_its_keys():
    assert list(tally(pd.Series(["b", "a", "b"])).items()) == [("a", 1), ("b", 2)]


def series(rows):
    columns = ["season", "Tournament", "Stage", "Match Type", "Team A", "Team B", "match_id"]
    return pd.DataFrame(rows, columns=columns).assign(**{"Match Name": ""})


def test_bracket_order_counts_all_pairs_and_pairs_that_share_a_team():
    frame = series(
        [
            (2024, "Cup", "Playoffs", "Semifinals", "Alpha", "Beta", 12),
            (2024, "Cup", "Playoffs", "Semifinals", "Gamma", "Delta", 13),
            (2024, "Cup", "Playoffs", "Grand Final", "Alpha", "Gamma", 11),  # created first
            (2024, "Cup", "Playoffs", "Group A", "Alpha", "Delta", 1),  # no place in a bracket
        ]
    )
    season = bracket_order(frame)["2024"]
    assert season["series"] == 4
    assert season["series_placed_in_a_bracket"] == 3
    assert season["by_track"]["knockout"] == {
        "pairs": 2,
        "pairs_in_the_wrong_id_order": 2,
        "same_team_pairs": 2,
        "same_team_pairs_in_the_wrong_id_order": 2,
    }


def test_stage_order_compares_every_series_of_two_stages():
    frame = series(
        [
            (2024, "Cup", "Group Stage", "Week 1", "Alpha", "Beta", 5),
            (2024, "Cup", "Group Stage", "Week 2", "Alpha", "Gamma", 9),
            (2024, "Cup", "Playoffs", "Semifinals", "Alpha", "Beta", 7),
            (2024, "Cup", "Playoffs", "Grand Final", "Alpha", "Gamma", 10),
        ]
    )
    assert stage_order(frame) == {
        "2024": {
            "Group Stage before Playoffs": {
                "tournaments": 1,
                "tournaments_fully_in_order": 0,
                "pairs": 4,
                "wrong_pairs": 1,
            }
        }
    }
