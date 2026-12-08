"""The VCT build and order-check commands, on small artificial inputs."""

import json
import sys

import pandas as pd

from ml.tests.vct_dataset import Dataset, regulation
from scripts import build_vct
from scripts.check_vct_order import rules_against_dates, wrong_pairs


def test_build_command_writes_the_tables_and_a_copy_of_the_report(tmp_path, monkeypatch, capsys):
    data = Dataset(tmp_path / "vct")
    data.add_map(2021, 1, 10, regulation())
    data.add_map(2021, 2, 20, regulation(), team_b="Gamma", scoreboard=False)
    output, copy = tmp_path / "normalized", tmp_path / "report.json"
    arguments = ["build_vct", str(data.write()), "--output", str(output), "--report", str(copy)]
    monkeypatch.setattr(sys, "argv", arguments)
    build_vct.main()
    assert sorted(path.name for path in output.iterdir()) == [
        "game_players.csv",
        "games.csv",
        "matches.csv",
        "players.csv",
        "quality_report.json",
        "rounds.csv",
        "stages.csv",
        "teams.csv",
        "tournaments.csv",
    ]
    assert copy.read_bytes() == (output / "quality_report.json").read_bytes()
    assert json.loads(copy.read_text())["rows"]["games"] == 1
    printed = capsys.readouterr().out
    assert "2021: kept 1 of 2 maps; left out {'no_scoreboard': 1}" in printed


def series(rows):
    columns = ["tournament", "stage", "match_type", "match_id", "team_a", "team_b", "date"]
    frame = pd.DataFrame(rows, columns=columns).assign(season=2021)
    return frame.assign(date=pd.to_datetime(frame.date))


def test_wrong_pairs_counts_series_an_order_puts_the_wrong_way_round():
    frame = series(
        [
            ("Cup", "Playoffs", "Semifinals", 1, "Alpha", "Beta", "2021-01-02"),
            ("Cup", "Playoffs", "Semifinals", 2, "Gamma", "Delta", "2021-01-01"),
            ("Cup", "Playoffs", "Grand Final", 3, "Alpha", "Gamma", "2021-01-03"),
            ("Other", "Playoffs", "Grand Final", 4, "Alpha", "Zeta", "2021-01-03"),
            ("Other", "Playoffs", "Semifinals", 5, "Eta", "Zeta", None),
        ]
    )
    counts = wrong_pairs(frame.assign(position=range(5)))
    # Four dated series give six pairs; the two played on 3 January have equal dates.
    assert counts["all_pairs"] == {"pairs": 5, "wrong": 1}
    assert counts["pairs_in_one_tournament"] == {"pairs": 3, "wrong": 1}
    assert counts["pairs_that_share_a_team"] == {"pairs": 3, "wrong": 0}
    # Alpha: 2 Jan, 3 Jan, 3 Jan. Gamma: 1 Jan, 3 Jan. Zeta has one dated series.
    assert counts["one_teams_consecutive_series"] == {"pairs": 2, "wrong": 0}
    reverse = wrong_pairs(frame.assign(position=[4, 3, 2, 1, 0]))
    assert reverse["all_pairs"] == {"pairs": 5, "wrong": 4}
    assert reverse["one_teams_consecutive_series"] == {"pairs": 2, "wrong": 2}


def test_rules_against_dates_counts_the_dated_pairs_each_rule_orders():
    frame = series(
        [
            ("Cup", "Group Stage", "Group A", 10, "Alpha", "Beta", "2021-01-01"),
            ("Cup", "Group Stage", "Group A", 11, "Gamma", "Delta", "2021-01-09"),
            ("Cup", "Playoffs", "Semifinals", 5, "Alpha", "Gamma", "2021-01-05"),
            ("Cup", "Playoffs", "Grand Final", 4, "Alpha", "Delta", None),
        ]
    )
    counts = rules_against_dates(frame)
    # Group Stage before Playoffs: two dated pairs. One has the dates the other way round,
    # and Match ID has both the other way round.
    assert counts["stage_pairs"] == {
        "rules": 1,
        "dated_pairs": 2,
        "dates_disagree": 1,
        "match_id_disagrees": 2,
    }
    # Semifinals before the final is a rule, but the final has no date.
    assert counts["bracket_steps"]["rules"] == 1
    assert counts["bracket_steps"]["dated_pairs"] == 0
    assert counts["tournament_pairs"]["rules"] == 0
