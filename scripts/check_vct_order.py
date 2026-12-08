"""Check the date-free order of play against the dates the current dataset has for 2021.

Usage:
    python -I -m scripts.check_vct_order data/vct --current data/source

The VCT dataset has no dates. ml/preprocessing/vct_order.py orders its series from tournament,
stage and round names, with Match ID deciding what the names leave open. The dataset the app
uses today records a date for 2,000-odd of the 2021 series. This script counts, on those
series, how often an order puts two series the wrong way round, for Match ID alone and with
each family of name rules switched on, and how often each rule itself disagrees with the
dates. It writes docs/vct-order-check.json and changes nothing else.

The rules were written while looking at these same dates, so the result says how well the
rules fit 2021, not how well they will do on seasons that have no dates.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ml.preprocessing.vct import read_table
from ml.preprocessing.vct_build import season_series
from ml.preprocessing.vct_order import KINDS, constraints, order_series

SEASON = 2021
ORDERS = {
    "match_id_alone": (),
    "with_round_names": ("bracket",),
    "with_round_and_stage_names": ("bracket", "stage"),
    "with_round_stage_and_tournament_names": ("bracket", "stage", "tournament"),
}


def dated_series(dataset, current):
    """The season's series with the two team names and, where the current data has one, a date."""
    ids = read_table(dataset, SEASON, "ids")
    series = season_series(SEASON, ids)
    titles = ids.drop_duplicates("Match ID").set_index("Match ID")["Match Name"]
    titles.index = pd.to_numeric(titles.index, errors="coerce")
    teams = series.match_id.map(titles).str.split(" vs ", regex=False)
    games = pd.read_csv(Path(current) / "games_joined.csv", usecols=["MatchID", "Date"])
    dates = pd.to_datetime(games.drop_duplicates("MatchID").set_index("MatchID").Date)
    return series.assign(
        team_a=teams.str[0].str.strip(),
        team_b=teams.str[1].str.strip(),
        date=series.match_id.map(dates),
    )


def wrong_pairs(ordered):
    """Pairs of dated series an order puts the wrong way round. Equal dates are not counted."""
    dated = ordered[ordered.date.notna()].sort_values("position")
    seconds = dated.date.to_numpy().astype("datetime64[s]").astype("int64")
    later = np.triu(np.ones((len(dated), len(dated)), dtype=bool), 1)
    wrong = later & (seconds[:, None] > seconds[None, :])
    differ = later & (seconds[:, None] != seconds[None, :])
    tournament = dated.tournament.to_numpy()
    same_tournament = tournament[:, None] == tournament[None, :]
    a, b = dated.team_a.to_numpy(), dated.team_b.to_numpy()
    share = (a[:, None] == a[None, :]) | (a[:, None] == b[None, :])
    share |= (b[:, None] == a[None, :]) | (b[:, None] == b[None, :])
    appearances = pd.concat([dated.assign(team=dated.team_a), dated.assign(team=dated.team_b)])
    steps = wrong_steps = 0
    for _, own in appearances.sort_values("position").groupby("team"):
        gaps = np.diff(own.date.to_numpy().astype("datetime64[s]").astype("int64"))
        steps += int((gaps != 0).sum())
        wrong_steps += int((gaps < 0).sum())

    def count(mask):
        return {"pairs": int((differ & mask).sum()), "wrong": int((wrong & mask).sum())}

    return {
        "all_pairs": count(True),
        "pairs_in_one_tournament": count(same_tournament),
        "pairs_that_share_a_team": count(share),
        "one_teams_consecutive_series": {"pairs": steps, "wrong": wrong_steps},
    }


def rules_against_dates(series):
    """For each kind of rule: the dated pairs it orders, and how many the dates contradict."""
    part = series.sort_values("match_id").reset_index(drop=True)
    seconds = part.date.to_numpy().astype("datetime64[s]").astype("float64")
    seconds[part.date.isna().to_numpy()] = np.nan
    identifiers = part.match_id.to_numpy()
    totals = {kind: {"rules": 0, "dated_pairs": 0, "dates_disagree": 0} for kind in KINDS}
    for kind in KINDS:
        totals[kind]["match_id_disagrees"] = 0
    for kind, earlier, later in constraints(part):
        first, second = seconds[earlier][:, None], seconds[later][None, :]
        differ = first != second  # False wherever either date is missing
        differ &= ~np.isnan(first) & ~np.isnan(second)
        totals[kind]["rules"] += 1
        totals[kind]["dated_pairs"] += int(differ.sum())
        totals[kind]["dates_disagree"] += int((differ & (first > second)).sum())
        by_id = identifiers[earlier][:, None] > identifiers[later][None, :]
        totals[kind]["match_id_disagrees"] += int((differ & by_id).sum())
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dataset", type=Path, help="directory holding vct_2021 ... vct_2026")
    parser.add_argument("--current", type=Path, required=True, help="directory of the dated data")
    parser.add_argument("--output", type=Path, default=Path("docs/vct-order-check.json"))
    args = parser.parse_args()
    series = dated_series(args.dataset, args.current)
    report = {
        "season": SEASON,
        "series": len(series),
        "series_with_a_date": int(series.date.notna().sum()),
        "orders": {},
        "rules_against_dates": rules_against_dates(series),
    }
    for name, rules in ORDERS.items():
        ordered, _ = order_series(series, rules)
        report["orders"][name] = wrong_pairs(ordered)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
